import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as medi_ml


class AppAccessAndValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = medi_ml.DB_PATH
        self.original_base = medi_ml.BASE
        self.original_backup_dir = medi_ml.BACKUP_DIR
        medi_ml.DB_PATH = Path(self.temp_dir.name) / "test.db"
        medi_ml.BASE = Path(self.temp_dir.name)
        medi_ml.BACKUP_DIR = Path(self.temp_dir.name) / "backups"
        medi_ml.app.config.update(TESTING=True)
        medi_ml.init_db()
        self.client = medi_ml.app.test_client()

    def tearDown(self):
        medi_ml.DB_PATH = self.original_db_path
        medi_ml.BASE = self.original_base
        medi_ml.BACKUP_DIR = self.original_backup_dir
        self.temp_dir.cleanup()

    def csrf_from(self, response):
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def test_pages_are_open_without_login(self):
        for path in (
            "/", "/patients", "/predict/tumor", "/predict/diabetes", "/models",
            "/activity", "/assessments", "/appointments",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/login").status_code, 404)
        self.assertEqual(self.client.get("/users").status_code, 404)

    def test_appointment_visit_and_follow_up_workflow(self):
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            cursor = conn.execute(
                "INSERT INTO patients (name, created) VALUES (?, ?)",
                ("Clinic Workflow Patient", "2026-01-01 12:00"),
            )
            patient_id = cursor.lastrowid
            conn.commit()

        page = self.client.get("/appointments")
        response = self.client.post("/appointments", data={
            "csrf_token": self.csrf_from(page),
            "patient_id": str(patient_id),
            "scheduled_at": "2030-05-01T10:30",
            "reason": "Routine review",
        })
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            appointment_id = conn.execute(
                "SELECT id FROM appointments WHERE patient_id=?", (patient_id,)
            ).fetchone()[0]

        page = self.client.get(f"/appointments/{appointment_id}/visit")
        response = self.client.post(f"/appointments/{appointment_id}/visit", data={
            "csrf_token": self.csrf_from(page),
            "notes": "Reviewed current symptoms and agreed on a care plan.",
            "follow_up_at": "2030-05-08T10:30",
            "follow_up_notes": "Return for routine follow-up.",
        })
        self.assertEqual(response.status_code, 302)

        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            original = conn.execute(
                "SELECT status FROM appointments WHERE id=?", (appointment_id,)
            ).fetchone()
            visit = conn.execute(
                "SELECT notes, follow_up_notes, follow_up_appointment_id "
                "FROM visits WHERE appointment_id=?", (appointment_id,)
            ).fetchone()
            follow_up = conn.execute(
                "SELECT patient_id, scheduled_at, reason, status FROM appointments WHERE id=?",
                (visit[2],),
            ).fetchone()
        self.assertEqual(original, ("Completed",))
        self.assertEqual(visit[:2], (
            "Reviewed current symptoms and agreed on a care plan.",
            "Return for routine follow-up.",
        ))
        self.assertEqual(
            follow_up, (patient_id, "2030-05-08 10:30", "Follow-up visit", "Scheduled")
        )
        patient_page = self.client.get(f"/patients/{patient_id}")
        self.assertIn(b"Appointments and visits", patient_page.data)
        self.assertIn(b"routine follow-up", patient_page.data)

        page = self.client.get(f"/appointments/{appointment_id}/visit")
        response = self.client.post(f"/appointments/{appointment_id}/visit", data={
            "csrf_token": self.csrf_from(page),
            "notes": "Updated encounter note.",
            "follow_up_at": "",
            "follow_up_notes": "",
        })
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            follow_up_status = conn.execute(
                "SELECT status FROM appointments WHERE id=?", (visit[2],)
            ).fetchone()
            follow_up_link = conn.execute(
                "SELECT follow_up_appointment_id FROM visits WHERE appointment_id=?",
                (appointment_id,),
            ).fetchone()
        self.assertEqual(follow_up_status, ("Cancelled",))
        self.assertEqual(follow_up_link, (None,))

    def test_appointment_and_visit_validation(self):
        patients_page = self.client.get("/patients")
        response = self.client.post("/appointments", data={
            "csrf_token": self.csrf_from(patients_page),
            "patient_id": "999",
            "scheduled_at": "2030-05-01T10:30",
            "reason": "Check-up",
        })
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0], 0)

            patient_id = conn.execute(
                "INSERT INTO patients (name, created) VALUES (?, ?)",
                ("Validation Patient", "2026-01-01 12:00"),
            ).lastrowid
            appointment_id = conn.execute(
                "INSERT INTO appointments "
                "(patient_id, scheduled_at, reason, created, updated) "
                "VALUES (?, ?, ?, ?, ?)",
                (patient_id, "2030-05-01 10:30", "Check-up", "2026-01-01", "2026-01-01"),
            ).lastrowid
            conn.commit()

        page = self.client.get(f"/appointments/{appointment_id}/visit")
        token = self.csrf_from(page)
        response = self.client.post(f"/appointments/{appointment_id}/visit", data={
            "csrf_token": token,
            "notes": "",
            "follow_up_at": "2030-04-30T10:30",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Visit notes are required", response.data)
        self.assertIn(b"Follow-up must be scheduled after", response.data)
        no_csrf = self.client.post(f"/appointments/{appointment_id}/status", data={
            "status": "Cancelled",
        })
        self.assertEqual(no_csrf.status_code, 400)

    def test_patient_age_is_validated_and_browser_posts_require_csrf(self):
        page = self.client.get("/patients")
        token = self.csrf_from(page)
        response = self.client.post("/patients/new", data={"name": "No CSRF"})
        self.assertEqual(response.status_code, 400)

        response = self.client.post("/patients/new", data={
            "csrf_token": token, "name": "Test Patient", "age": "121",
        })
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0], 0)

        response = self.client.post("/patients/new", data={
            "csrf_token": token, "name": "Test Patient", "age": "42", "sex": "Other",
        })
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            row = conn.execute("SELECT name, age, sex FROM patients").fetchone()
        self.assertEqual(row, ("Test Patient", 42, "Other"))

    def test_prediction_forms_and_api_reject_invalid_values(self):
        page = self.client.get("/predict/tumor")
        response = self.client.post("/predict/tumor", data={
            "csrf_token": self.csrf_from(page),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"must be a number", response.data)

        response = self.client.post("/api/predict/tumor", json={})
        self.assertEqual(response.status_code, 400)
        self.assertIn("missing field", response.get_json()["error"])

        response = self.client.post(
            "/api/predict/tumor", json={"mean radius": float("inf")},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("between", response.get_json()["error"])

    def test_assessment_filters_combine_patient_model_level_and_date(self):
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            patient_a = conn.execute(
                "INSERT INTO patients (name, created) VALUES (?, ?)",
                ("Alice Example", "2026-01-01 12:00"),
            ).lastrowid
            patient_b = conn.execute(
                "INSERT INTO patients (name, created) VALUES (?, ?)",
                ("Bob Example", "2026-01-01 12:00"),
            ).lastrowid
            assessments = [
                (patient_a, "tumor", 87.5, "High", "2026-03-10 09:30"),
                (patient_a, "diabetes", 120.0, "Moderate", "2026-03-11 14:45"),
                (patient_b, "tumor", 12.5, "Low", "2026-03-10 09:30"),
                (patient_a, "tumor", 55.5, "Moderate", "2026-03-20 23:59"),
                (patient_a, "tumor", 91.0, "High", "2026-04-01 00:00"),
            ]
            conn.executemany(
                "INSERT INTO predictions "
                "(patient_id, model, inputs, score, level, label, created) "
                "VALUES (?, ?, '{}', ?, ?, 'test result', ?)",
                assessments,
            )
            conn.commit()

        response = self.client.get(
            "/assessments?patient=Alice&model=tumor&level=High"
            "&date_from=2026-03-10&date_to=2026-03-31"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"1 result", response.data)
        self.assertIn(b"87.5", response.data)
        self.assertNotIn(b"55.5", response.data)
        self.assertNotIn(b"91.0", response.data)
        self.assertNotIn(b"120.0", response.data)
        self.assertNotIn(b"12.5", response.data)

        date_only = self.client.get(
            "/assessments?date_from=2026-03-20&date_to=2026-03-20"
        )
        self.assertEqual(date_only.status_code, 200)
        self.assertIn(b"55.5", date_only.data)
        self.assertNotIn(b"87.5", date_only.data)

    def test_assessment_filters_reject_invalid_model_risk_and_date_ranges(self):
        for query in (
            "?model=unknown",
            "?level=Critical",
            "?date_from=not-a-date",
            "?date_from=2026-04-01&date_to=2026-03-01",
        ):
            with self.subTest(query=query):
                response = self.client.get(f"/assessments{query}")
                self.assertEqual(response.status_code, 400)
                self.assertIn(b"flash error", response.data)

    def test_patient_summary_returns_pdf_without_login(self):
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            cursor = conn.execute(
                "INSERT INTO patients (name, age, sex, phone, notes, created) "
                "VALUES (?,?,?,?,?,?)",
                ("PDF Test", 39, "Other", "", "Summary note", "2026-01-01 12:00"),
            )
            patient_id = cursor.lastrowid
            conn.commit()

        response = self.client.get(f"/patients/{patient_id}/summary.pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertTrue(response.data.startswith(b"%PDF"))

    def test_patient_record_can_be_edited_without_changing_history(self):
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            cursor = conn.execute(
                "INSERT INTO patients (name, age, sex, phone, notes, created) "
                "VALUES (?,?,?,?,?,?)",
                ("Before Edit", 39, "Other", "123", "Old notes", "2026-01-01 12:00"),
            )
            patient_id = cursor.lastrowid
            conn.execute(
                "INSERT INTO predictions (patient_id, model, inputs, score, level, label, created) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (patient_id, "tumor", "{}", 4.2, "Low", "Low risk", "2026-01-02 12:00"),
            )
            conn.commit()

        page = self.client.get(f"/patients/{patient_id}/edit")
        self.assertEqual(page.status_code, 200)
        token = self.csrf_from(page)
        invalid = self.client.post(f"/patients/{patient_id}/edit", data={
            "csrf_token": token, "name": "Changed Name", "age": "121",
        })
        self.assertEqual(invalid.status_code, 400)
        self.assertIn(b"Age must be a whole number", invalid.data)

        response = self.client.post(f"/patients/{patient_id}/edit", data={
            "csrf_token": token,
            "name": "Updated Patient",
            "age": "40",
            "sex": "Female",
            "phone": "555-0100",
            "notes": "Updated notes",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], f"/patients/{patient_id}")
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            patient = conn.execute(
                "SELECT name, age, sex, phone, notes, created FROM patients WHERE id=?",
                (patient_id,),
            ).fetchone()
            history_count = conn.execute(
                "SELECT COUNT(*) FROM predictions WHERE patient_id=?", (patient_id,)
            ).fetchone()[0]
        self.assertEqual(patient, (
            "Updated Patient", 40, "Female", "555-0100", "Updated notes", "2026-01-01 12:00",
        ))
        self.assertEqual(history_count, 1)
        self.assertEqual(self.client.get("/patients/99999/edit").status_code, 404)

    def test_mobile_layout_and_patient_edit_links_render(self):
        response = self.client.get("/patients")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"@media(max-width:700px)", response.data)
        self.assertIn(b"table-wrap", response.data)

    def test_backup_and_restore_cli_preserve_data_and_create_safety_copy(self):
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            conn.execute(
                "INSERT INTO patients (name, age, sex, phone, notes, created) "
                "VALUES (?,?,?,?,?,?)",
                ("Backed Up Patient", 45, "Other", "", "", "2026-01-01 12:00"),
            )
            conn.commit()

        backup_path = Path(self.temp_dir.name) / "private" / "backup.db"
        runner = medi_ml.app.test_cli_runner()
        backup_result = runner.invoke(
            args=["backup-db", "--output", str(backup_path)]
        )
        self.assertEqual(backup_result.exit_code, 0, backup_result.output)
        medi_ml.validate_database(backup_path)
        duplicate_backup = medi_ml.app.test_cli_runner().invoke(
            args=["backup-db", "--output", str(backup_path)]
        )
        self.assertNotEqual(duplicate_backup.exit_code, 0)

        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            conn.execute("DELETE FROM patients")
            conn.commit()

        restore_result = runner.invoke(
            args=["restore-db", "--input", str(backup_path), "--yes"]
        )
        self.assertEqual(restore_result.exit_code, 0, restore_result.output)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            names = conn.execute("SELECT name FROM patients").fetchall()
        self.assertEqual(names, [("Backed Up Patient",)])
        safety_copies = list((Path(self.temp_dir.name) / "backups").glob(
            "medml-pre-restore-*.db"
        ))
        self.assertEqual(len(safety_copies), 1)
        with closing(sqlite3.connect(safety_copies[0])) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0], 0)

    def test_restore_rejects_invalid_backup_without_changing_live_database(self):
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            conn.execute(
                "INSERT INTO patients (name, created) VALUES (?,?)",
                ("Keep This Patient", "2026-01-01 12:00"),
            )
            conn.commit()
        invalid_path = Path(self.temp_dir.name) / "invalid.db"
        invalid_path.write_text("not a sqlite database", encoding="utf-8")

        result = medi_ml.app.test_cli_runner().invoke(
            args=["restore-db", "--input", str(invalid_path), "--yes"]
        )
        self.assertNotEqual(result.exit_code, 0)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            names = conn.execute("SELECT name FROM patients").fetchall()
        self.assertEqual(names, [("Keep This Patient",)])

    def test_restore_upgrades_older_database_with_workflow_tables(self):
        old_backup = Path(self.temp_dir.name) / "old-backup.db"
        with closing(sqlite3.connect(old_backup)) as conn:
            conn.executescript("""
                CREATE TABLE patients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    age INTEGER,
                    sex TEXT,
                    phone TEXT,
                    notes TEXT,
                    created TEXT NOT NULL
                );
                CREATE TABLE predictions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    patient_id INTEGER REFERENCES patients(id) ON DELETE CASCADE,
                    model TEXT NOT NULL,
                    inputs TEXT NOT NULL,
                    score REAL NOT NULL,
                    level TEXT NOT NULL,
                    label TEXT NOT NULL,
                    created TEXT NOT NULL
                );
                INSERT INTO patients (name, created) VALUES ('Legacy patient', '2025-01-01 12:00');
            """)

        result = medi_ml.app.test_cli_runner().invoke(
            args=["restore-db", "--input", str(old_backup), "--yes"]
        )
        self.assertEqual(result.exit_code, 0, result.output)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            patient = conn.execute("SELECT name FROM patients").fetchone()
        self.assertIn("appointments", tables)
        self.assertIn("visits", tables)
        self.assertEqual(patient, ("Legacy patient",))

    def test_activity_tracks_patient_lifecycle_and_saved_assessment(self):
        page = self.client.get("/patients")
        token = self.csrf_from(page)
        response = self.client.post("/patients/new", data={
            "csrf_token": token,
            "name": "Activity Patient",
            "age": "37",
            "notes": "Do not store this private note in the activity log.",
        })
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            patient_id = conn.execute(
                "SELECT id FROM patients WHERE name='Activity Patient'"
            ).fetchone()[0]

        page = self.client.get(f"/patients/{patient_id}/edit")
        response = self.client.post(f"/patients/{patient_id}/edit", data={
            "csrf_token": self.csrf_from(page),
            "name": "Activity Patient Updated",
            "age": "38",
            "sex": "Other",
            "phone": "",
            "notes": "Updated private note.",
        })
        self.assertEqual(response.status_code, 302)

        page = self.client.get("/predict/tumor")
        prediction_data = {
            "csrf_token": self.csrf_from(page),
            "patient_id": str(patient_id),
        }
        prediction_data.update({
            feature[0]: str(feature[2]) for feature in medi_ml.TUMOR_SPEC
        })
        response = self.client.post("/predict/tumor", data=prediction_data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Saved to patient record", response.data)

        patient_activity = self.client.get(f"/patients/{patient_id}")
        self.assertEqual(patient_activity.status_code, 200)
        self.assertIn(b"Patient Created", patient_activity.data)
        self.assertIn(b"Patient Updated", patient_activity.data)
        self.assertIn(b"Assessment Saved", patient_activity.data)
        self.assertIn(b"Changed fields: name, age, sex, notes.", patient_activity.data)

        delete_page = self.client.get(f"/patients/{patient_id}")
        delete_response = self.client.post(
            f"/patients/{patient_id}/delete",
            data={"csrf_token": self.csrf_from(delete_page)},
        )
        self.assertEqual(delete_response.status_code, 302)
        with closing(sqlite3.connect(medi_ml.DB_PATH)) as conn:
            events = conn.execute(
                "SELECT action, patient_name, details FROM activity_log "
                "WHERE patient_id=? ORDER BY id",
                (patient_id,),
            ).fetchall()
            all_event_details = conn.execute(
                "SELECT GROUP_CONCAT(details, ' ') FROM activity_log WHERE patient_id=?",
                (patient_id,),
            ).fetchone()[0]
            remaining_patient_count = conn.execute(
                "SELECT COUNT(*) FROM patients WHERE id=?", (patient_id,)
            ).fetchone()[0]
        self.assertEqual(
            [event[0] for event in events],
            ["patient_created", "patient_updated", "assessment_saved", "patient_deleted"],
        )
        self.assertEqual(events[-1][1], "Activity Patient Updated")
        self.assertEqual(remaining_patient_count, 0)
        self.assertIn("1 saved assessment", events[-1][2])
        self.assertNotIn("private note", all_event_details)

        activity_page = self.client.get("/activity")
        self.assertEqual(activity_page.status_code, 200)
        self.assertIn(b"(deleted record)", activity_page.data)
        self.assertIn(b"Activity Patient Updated", activity_page.data)


if __name__ == "__main__":
    unittest.main()
