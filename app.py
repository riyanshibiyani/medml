"""Medical Management System - Flask app with ML-assisted risk screening.

Run:  python app.py   ->  http://127.0.0.1:5000
"""
import csv
import io
import json
import os
import secrets
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import click
import joblib
import numpy as np
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.exceptions import BadRequest
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BASE = Path(__file__).parent
DB_PATH = BASE / "medml.db"
MODEL_DIR = BASE / "models"
BACKUP_DIR = Path.home() / ".medml" / "backups"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
)

# --------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------
TUMOR_SPEC = [
    # name, label, default, step, min, max, hint
    ("mean radius", "Mean radius", 14.1, 0.01, 5, 30, "Average distance from centre to perimeter"),
    ("mean texture", "Mean texture", 19.3, 0.01, 8, 45, "Std. dev. of gray-scale values"),
    ("mean perimeter", "Mean perimeter", 92.0, 0.1, 40, 200, "Mean size of the core tumour"),
    ("mean area", "Mean area", 655.0, 1, 100, 2600, "Mean area of the nuclei"),
    ("mean smoothness", "Mean smoothness", 0.096, 0.0001, 0.04, 0.2, "Local variation in radius lengths"),
    ("mean compactness", "Mean compactness", 0.104, 0.0001, 0.01, 0.4, "Perimeter² / area − 1.0"),
    ("mean concavity", "Mean concavity", 0.089, 0.0001, 0, 0.5, "Severity of concave portions"),
    ("mean concave points", "Mean concave points", 0.049, 0.0001, 0, 0.25, "Number of concave portions"),
]
TUMOR_SAMPLES = {
    "Typical benign": [12.0, 18.0, 78.0, 450.0, 0.092, 0.075, 0.035, 0.020],
    "Typical malignant": [20.0, 22.0, 132.0, 1300.0, 0.105, 0.160, 0.200, 0.110],
}
DIABETES_SPEC = [
    ("age", "Age (years)", 48, 1, 18, 100, ""),
    ("sex", "Sex (1 = male, 2 = female)", 1, 1, 1, 2, ""),
    ("bmi", "BMI", 26.4, 0.1, 15, 50, "kg/m²"),
    ("bp", "Mean blood pressure", 94.6, 0.1, 55, 135, "mmHg (average of systolic & diastolic)"),
    ("s1", "Total cholesterol (s1)", 189, 1, 90, 350, "mg/dL"),
    ("s2", "LDL cholesterol (s2)", 115, 1, 40, 250, "mg/dL"),
    ("s3", "HDL cholesterol (s3)", 49, 1, 20, 100, "mg/dL"),
    ("s6", "Blood glucose (s6)", 91, 1, 55, 220, "mg/dL"),
]
DIABETES_SAMPLES = {
    "Low-risk profile": [30, 1, 21.5, 80, 160, 90, 62, 80],
    "High-risk profile": [63, 2, 33.0, 112, 240, 150, 38, 120],
}

_models = {}


def get_model(name):
    if name not in _models:
        path = MODEL_DIR / f"{name}.joblib"
        if not path.exists():  # train on first run if needed
            import train
            train.train_tumor()
            train.train_diabetes()
        _models[name] = joblib.load(path)
    return _models[name]


def predict_tumor(values):
    bundle = get_model("tumor")
    p_mal = float(bundle["model"].predict_proba([values])[0][0])  # class 0 = malignant
    level = "High" if p_mal >= 0.7 else "Moderate" if p_mal >= 0.3 else "Low"
    label = f"{level} risk of malignancy"
    return {"score": round(p_mal * 100, 1), "unit": "% malignant probability",
            "level": level, "label": label}


def predict_diabetes(values):
    bundle = get_model("diabetes")
    score = float(bundle["model"].predict([values])[0])
    q1, q2, q3 = bundle["quartiles"]
    level = "Low" if score < q1 else "Moderate" if score < q3 else "High"
    return {"score": round(score, 1), "unit": "progression index (higher = faster progression)",
            "level": level, "label": f"{level} expected disease progression"}


PREDICTORS = {
    "tumor": dict(title="Tumour Malignancy Screening", fn=predict_tumor, spec=TUMOR_SPEC,
                  samples=TUMOR_SAMPLES,
                  blurb="Enter cell-nucleus measurements from a fine-needle aspirate to estimate the probability that a tumour is malignant."),
    "diabetes": dict(title="Diabetes Progression Risk", fn=predict_diabetes, spec=DIABETES_SPEC,
                     samples=DIABETES_SAMPLES,
                     blurb="Estimate how quickly diabetes is likely to progress over the next year from baseline vitals and blood tests."),
}

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    age INTEGER,
    sex TEXT,
    phone TEXT,
    notes TEXT,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER REFERENCES patients(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    inputs TEXT NOT NULL,
    score REAL NOT NULL,
    level TEXT NOT NULL,
    label TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER,
    patient_name TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    scheduled_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Scheduled'
        CHECK (status IN ('Scheduled', 'Completed', 'Cancelled', 'No-show')),
    created TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    appointment_id INTEGER NOT NULL UNIQUE REFERENCES appointments(id) ON DELETE CASCADE,
    patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    notes TEXT NOT NULL,
    follow_up_notes TEXT NOT NULL DEFAULT '',
    follow_up_appointment_id INTEGER REFERENCES appointments(id) ON DELETE SET NULL,
    created TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_log_patient_id ON activity_log(patient_id);
CREATE INDEX IF NOT EXISTS idx_appointments_patient_id ON appointments(patient_id);
CREATE INDEX IF NOT EXISTS idx_appointments_schedule ON appointments(status, scheduled_at);
"""


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(SCHEMA)
    finally:
        conn.close()


def validate_database(path):
    if not path.is_file():
        raise ValueError(f"Database file not found: {path}")
    conn = sqlite3.connect(path)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ValueError(f"Database integrity check failed: {integrity}")
        tables = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        missing = {"patients", "predictions"} - tables
        if missing:
            raise ValueError(f"Database is missing required tables: {', '.join(sorted(missing))}")
    finally:
        conn.close()


def backup_database(source_path, destination_path):
    source_path = Path(source_path).resolve()
    destination_path = Path(destination_path).resolve()
    if source_path == destination_path:
        raise ValueError("Backup destination must be different from the live database.")
    if destination_path.exists():
        raise FileExistsError(f"Backup already exists: {destination_path}")
    validate_database(source_path)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(source_path)) as source:
            with closing(sqlite3.connect(destination_path)) as destination:
                source.backup(destination)
        validate_database(destination_path)
    except (sqlite3.Error, ValueError):
        destination_path.unlink(missing_ok=True)
        raise


@app.cli.command("backup-db")
@click.option("--output", type=click.Path(path_type=Path), default=None,
              help="Private destination file (defaults to ~/.medml/backups/).")
def backup_db_command(output):
    """Create a consistent SQLite backup without exposing it over the web."""
    destination = output or (
        BACKUP_DIR / f"medml-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.db"
    )
    try:
        backup_database(DB_PATH, destination)
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Database backup created: {destination.resolve()}")


@app.cli.command("restore-db")
@click.option("--input", "source", required=True, type=click.Path(path_type=Path, exists=True,
                                                                  dir_okay=False),
              help="Path to a previously created SQLite backup.")
@click.option("--yes", is_flag=True, help="Skip the interactive restore confirmation.")
def restore_db_command(source, yes):
    """Restore a backup after preserving the current database as a safety copy."""
    if not yes:
        click.confirm(
            "Replace all current patient and assessment data? A safety backup will be created first.",
            abort=True,
        )
    source = source.resolve()
    target = DB_PATH.resolve()
    if source == target:
        raise click.ClickException("The restore source must be different from the live database.")
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safety_copy = BACKUP_DIR / f"medml-pre-restore-{timestamp}.db"
    temporary_path = None
    try:
        validate_database(source)
        backup_database(target, safety_copy)
        with tempfile.NamedTemporaryFile(
            prefix="medml-restore-", suffix=".tmp", dir=target.parent, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
        with closing(sqlite3.connect(source)) as source_conn:
            with closing(sqlite3.connect(temporary_path)) as destination_conn:
                source_conn.backup(destination_conn)
                destination_conn.executescript(SCHEMA)
        validate_database(temporary_path)
        os.replace(temporary_path, target)
        temporary_path = None
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    click.echo(f"Database restored. Previous data is backed up at: {safety_copy.resolve()}")


def csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)
    return session["_csrf_token"]


@app.context_processor
def inject_csrf_token():
    return {"csrf_token": csrf_token}


@app.before_request
def protect_browser_forms():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if request.endpoint and request.endpoint.startswith("api_"):
            return None
        supplied = request.form.get("csrf_token", "")
        expected = session.get("_csrf_token", "")
        if not expected or not secrets.compare_digest(supplied, expected):
            abort(400, description="Invalid or missing CSRF token.")


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def record_activity(patient_id, patient_name, action, details):
    db().execute(
        "INSERT INTO activity_log (patient_id, patient_name, action, details, created) "
        "VALUES (?, ?, ?, ?, ?)",
        (patient_id, patient_name, action, details, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------
@app.route("/")
def dashboard():
    d = db()
    stats = {
        "patients": d.execute("SELECT COUNT(*) FROM patients").fetchone()[0],
        "predictions": d.execute("SELECT COUNT(*) FROM predictions").fetchone()[0],
        "high": d.execute("SELECT COUNT(*) FROM predictions WHERE level='High'").fetchone()[0],
    }
    levels = {r["level"]: r["n"] for r in d.execute(
        "SELECT level, COUNT(*) n FROM predictions GROUP BY level")}
    by_model = {r["model"]: r["n"] for r in d.execute(
        "SELECT model, COUNT(*) n FROM predictions GROUP BY model")}
    recent = d.execute(
        """SELECT p.*, pt.name AS patient FROM predictions p
           LEFT JOIN patients pt ON pt.id = p.patient_id
           ORDER BY p.id DESC LIMIT 8""").fetchall()
    upcoming_appointments = d.execute(
        """SELECT a.*, p.name AS patient_name FROM appointments a
           JOIN patients p ON p.id = a.patient_id
           WHERE a.status='Scheduled' AND a.scheduled_at >= ?
           ORDER BY a.scheduled_at ASC LIMIT 5""",
        (now(),),
    ).fetchall()
    return render_template("dashboard.html", stats=stats, levels=levels,
                           by_model=by_model, recent=recent, predictors=PREDICTORS,
                           upcoming_appointments=upcoming_appointments)


@app.route("/activity")
def activity():
    events = db().execute(
        """SELECT a.*, p.id AS current_patient_id
           FROM activity_log a
           LEFT JOIN patients p ON p.id = a.patient_id
           ORDER BY a.id DESC LIMIT 200"""
    ).fetchall()
    return render_template("activity.html", events=events)


def parse_appointment_form():
    raw_patient_id = request.form.get("patient_id", "").strip()
    try:
        patient_id = int(raw_patient_id)
    except (TypeError, ValueError):
        return None, "Select a valid patient."
    patient = db().execute("SELECT id, name FROM patients WHERE id=?", (patient_id,)).fetchone()
    if patient is None:
        return None, "The selected patient does not exist."

    raw_scheduled_at = request.form.get("scheduled_at", "").strip()
    try:
        scheduled_at = datetime.strptime(raw_scheduled_at, "%Y-%m-%dT%H:%M")
    except ValueError:
        return None, "Enter a valid appointment date and time."

    reason = request.form.get("reason", "").strip()
    if not reason:
        return None, "Appointment reason is required."
    if len(reason) > 300:
        return None, "Appointment reason must be 300 characters or fewer."
    return {
        "patient_id": patient_id,
        "patient_name": patient["name"],
        "scheduled_at": scheduled_at.strftime("%Y-%m-%d %H:%M"),
        "reason": reason,
    }, None


@app.route("/appointments", methods=["GET", "POST"])
def appointments():
    if request.method == "POST":
        values, error = parse_appointment_form()
        if error:
            flash(error, "error")
            return redirect(url_for("appointments"))
        timestamp = now()
        cursor = db().execute(
            "INSERT INTO appointments "
            "(patient_id, scheduled_at, reason, created, updated) VALUES (?, ?, ?, ?, ?)",
            (values["patient_id"], values["scheduled_at"], values["reason"], timestamp, timestamp),
        )
        record_activity(
            values["patient_id"], values["patient_name"], "appointment_scheduled",
            f"Appointment #{cursor.lastrowid} scheduled for {values['scheduled_at']}.",
        )
        db().commit()
        flash(f"Appointment scheduled for {values['patient_name']}.", "ok")
        return redirect(url_for("appointments"))

    patients = db().execute("SELECT id, name FROM patients ORDER BY name").fetchall()
    rows = db().execute(
        """SELECT a.*, p.name AS patient_name
           FROM appointments a JOIN patients p ON p.id = a.patient_id
           ORDER BY CASE a.status WHEN 'Scheduled' THEN 0 ELSE 1 END,
                    a.scheduled_at ASC, a.id ASC
           LIMIT 500"""
    ).fetchall()
    return render_template("appointments.html", patients=patients, rows=rows)


@app.route("/appointments/<int:appointment_id>/status", methods=["POST"])
def appointment_status(appointment_id):
    appointment = db().execute(
        """SELECT a.*, p.name AS patient_name FROM appointments a
           JOIN patients p ON p.id = a.patient_id WHERE a.id=?""",
        (appointment_id,),
    ).fetchone()
    if appointment is None:
        abort(404)
    status = request.form.get("status", "")
    if status not in ("Cancelled", "No-show") or appointment["status"] != "Scheduled":
        abort(400, description="Only scheduled appointments can be cancelled or marked no-show.")
    db().execute(
        "UPDATE appointments SET status=?, updated=? WHERE id=?",
        (status, now(), appointment_id),
    )
    record_activity(
        appointment["patient_id"], appointment["patient_name"], "appointment_updated",
        f"Appointment #{appointment_id} marked {status.lower()}.",
    )
    db().commit()
    flash(f"Appointment marked {status.lower()}.", "ok")
    return redirect(url_for("appointments"))


@app.route("/appointments/<int:appointment_id>/visit", methods=["GET", "POST"])
def appointment_visit(appointment_id):
    appointment = db().execute(
        """SELECT a.*, p.name AS patient_name FROM appointments a
           JOIN patients p ON p.id = a.patient_id WHERE a.id=?""",
        (appointment_id,),
    ).fetchone()
    if appointment is None:
        abort(404)
    if appointment["status"] in ("Cancelled", "No-show"):
        abort(409, description="Cancelled or missed appointments cannot have visit notes.")

    visit = db().execute(
        "SELECT * FROM visits WHERE appointment_id=?", (appointment_id,)
    ).fetchone()
    form_values = dict(visit) if visit else {}
    if request.method == "POST":
        notes = request.form.get("notes", "").strip()
        follow_up_notes = request.form.get("follow_up_notes", "").strip()
        raw_follow_up_at = request.form.get("follow_up_at", "").strip()
        errors = []
        if not notes:
            errors.append("Visit notes are required.")
        if len(notes) > 5000:
            errors.append("Visit notes must be 5000 characters or fewer.")
        if len(follow_up_notes) > 1000:
            errors.append("Follow-up instructions must be 1000 characters or fewer.")
        follow_up_at = None
        if raw_follow_up_at:
            try:
                follow_up_at = datetime.strptime(raw_follow_up_at, "%Y-%m-%dT%H:%M")
                scheduled_at = datetime.strptime(appointment["scheduled_at"], "%Y-%m-%d %H:%M")
                if follow_up_at <= scheduled_at:
                    errors.append("Follow-up must be scheduled after this appointment.")
            except ValueError:
                errors.append("Enter a valid follow-up date and time.")

        form_values.update({
            "notes": notes,
            "follow_up_notes": follow_up_notes,
            "follow_up_at": raw_follow_up_at,
        })
        if errors:
            return render_template(
                "visit_note.html", appointment=appointment, visit=form_values, error=" ".join(errors)
            ), 400

        timestamp = now()
        follow_up_id = visit["follow_up_appointment_id"] if visit else None
        follow_up = None
        if follow_up_id:
            follow_up = db().execute(
                "SELECT id, status FROM appointments WHERE id=?", (follow_up_id,)
            ).fetchone()
        if follow_up_at:
            follow_up_scheduled = follow_up_at.strftime("%Y-%m-%d %H:%M")
            if follow_up and follow_up["status"] == "Scheduled":
                db().execute(
                    "UPDATE appointments SET scheduled_at=?, updated=? WHERE id=?",
                    (follow_up_scheduled, timestamp, follow_up_id),
                )
            else:
                cursor = db().execute(
                    "INSERT INTO appointments "
                    "(patient_id, scheduled_at, reason, created, updated) VALUES (?, ?, ?, ?, ?)",
                    (appointment["patient_id"], follow_up_scheduled, "Follow-up visit",
                     timestamp, timestamp),
                )
                follow_up_id = cursor.lastrowid
            follow_up_description = f"Follow-up appointment #{follow_up_id} scheduled."
        else:
            if follow_up and follow_up["status"] == "Scheduled":
                db().execute(
                    "UPDATE appointments SET status='Cancelled', updated=? WHERE id=?",
                    (timestamp, follow_up_id),
                )
                follow_up_id = None
            follow_up_description = "No follow-up appointment scheduled."

        if visit:
            db().execute(
                """UPDATE visits SET notes=?, follow_up_notes=?, follow_up_appointment_id=?,
                   updated=? WHERE id=?""",
                (notes, follow_up_notes, follow_up_id, timestamp, visit["id"]),
            )
        else:
            db().execute(
                """INSERT INTO visits
                   (appointment_id, patient_id, notes, follow_up_notes,
                    follow_up_appointment_id, created, updated)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (appointment_id, appointment["patient_id"], notes, follow_up_notes,
                 follow_up_id, timestamp, timestamp),
            )
        db().execute(
            "UPDATE appointments SET status='Completed', updated=? WHERE id=?",
            (timestamp, appointment_id),
        )
        record_activity(
            appointment["patient_id"], appointment["patient_name"], "visit_recorded",
            f"Visit note recorded for appointment #{appointment_id}. {follow_up_description}",
        )
        db().commit()
        flash("Visit note saved.", "ok")
        return redirect(url_for("patient_detail", pid=appointment["patient_id"]))

    if visit:
        linked_follow_up = db().execute(
            "SELECT scheduled_at, status FROM appointments WHERE id=?",
            (visit["follow_up_appointment_id"],),
        ).fetchone() if visit["follow_up_appointment_id"] else None
        form_values["follow_up_at"] = (
            datetime.strptime(linked_follow_up["scheduled_at"], "%Y-%m-%d %H:%M")
            .strftime("%Y-%m-%dT%H:%M")
            if linked_follow_up and linked_follow_up["status"] == "Scheduled" else ""
        )
    return render_template(
        "visit_note.html", appointment=appointment, visit=form_values, error=None
    )


@app.route("/assessments")
def assessments():
    filters = {
        "patient": request.args.get("patient", "").strip()[:100],
        "model": request.args.get("model", "").strip(),
        "level": request.args.get("level", "").strip(),
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
    }
    error = None
    for field in ("date_from", "date_to"):
        if filters[field]:
            try:
                parsed_date = datetime.strptime(filters[field], "%Y-%m-%d")
                filters[field] = parsed_date.strftime("%Y-%m-%d")
            except ValueError:
                error = "Enter valid dates using the date picker."
                break
    if filters["model"] and filters["model"] not in PREDICTORS:
        error = "Select a valid assessment model."
    if filters["level"] and filters["level"] not in ("Low", "Moderate", "High"):
        error = "Select a valid risk level."
    if (not error and filters["date_from"] and filters["date_to"]
            and filters["date_from"] > filters["date_to"]):
        error = "Start date must be on or before end date."

    rows = []
    total = 0
    if not error:
        conditions = []
        params = []
        if filters["patient"]:
            conditions.append("pt.name LIKE ?")
            params.append(f"%{filters['patient']}%")
        if filters["model"]:
            conditions.append("pr.model = ?")
            params.append(filters["model"])
        if filters["level"]:
            conditions.append("pr.level = ?")
            params.append(filters["level"])
        if filters["date_from"]:
            conditions.append("pr.created >= ?")
            params.append(f"{filters['date_from']} 00:00")
        if filters["date_to"]:
            conditions.append("pr.created <= ?")
            params.append(f"{filters['date_to']} 23:59:59")
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        d = db()
        total = d.execute(
            f"SELECT COUNT(*) FROM predictions pr JOIN patients pt ON pt.id=pr.patient_id {where}",
            params,
        ).fetchone()[0]
        rows = d.execute(
            f"""SELECT pr.*, pt.name AS patient_name
                FROM predictions pr
                JOIN patients pt ON pt.id=pr.patient_id
                {where}
                ORDER BY pr.id DESC
                LIMIT 500""",
            params,
        ).fetchall()

    return render_template(
        "assessments.html", rows=rows, filters=filters, error=error,
        total=total, predictors=PREDICTORS,
    ), 400 if error else 200


@app.route("/patients")
def patients():
    q = request.args.get("q", "").strip()
    if q:
        rows = db().execute(
            """SELECT p.*, pr.level AS latest_level, pr.score AS latest_score, pr.model AS latest_model
               FROM patients p
               LEFT JOIN predictions pr ON pr.id = (
                   SELECT MAX(p2.id) FROM predictions p2 WHERE p2.patient_id = p.id
               )
               WHERE p.name LIKE ? OR p.phone LIKE ?
               ORDER BY p.id DESC""",
            (f"%{q}%", f"%{q}%")).fetchall()
    else:
        rows = db().execute(
            """SELECT p.*, pr.level AS latest_level, pr.score AS latest_score, pr.model AS latest_model
               FROM patients p
               LEFT JOIN predictions pr ON pr.id = (
                   SELECT MAX(p2.id) FROM predictions p2 WHERE p2.patient_id = p.id
               )
               ORDER BY p.id DESC""").fetchall()
    return render_template("patients.html", rows=rows, q=q)


@app.route("/patients/export")
def patients_export():
    rows = db().execute(
        """SELECT p.*, pr.level AS latest_level, pr.score AS latest_score, pr.model AS latest_model
           FROM patients p
           LEFT JOIN predictions pr ON pr.id = (
               SELECT MAX(p2.id) FROM predictions p2 WHERE p2.patient_id = p.id
           )
           ORDER BY p.id DESC""").fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "name", "age", "sex", "phone", "created", "latest_model", "latest_score", "latest_level"])
    for row in rows:
        writer.writerow([
            row["id"], row["name"], row["age"], row["sex"], row["phone"], row["created"],
            "" if row["latest_model"] is None else row["latest_model"],
            "" if row["latest_score"] is None else row["latest_score"],
            "" if row["latest_level"] is None else row["latest_level"]
        ])
    response = Response(output.getvalue(), mimetype="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=patients_export.csv"
    return response


def parse_patient_form():
    name = request.form.get("name", "").strip()
    if not name:
        return None, "Patient name is required."
    if len(name) > 100:
        return None, "Patient name must be 100 characters or fewer."
    raw_age = request.form.get("age", "").strip()
    if raw_age:
        try:
            age = int(raw_age)
        except ValueError:
            return None, "Age must be a whole number between 0 and 120."
        if age < 0 or age > 120:
            return None, "Age must be a whole number between 0 and 120."
    else:
        age = None
    sex = request.form.get("sex", "")
    if sex not in ("", "Male", "Female", "Other"):
        return None, "Select a valid sex value."
    phone = request.form.get("phone", "").strip()
    notes = request.form.get("notes", "").strip()
    if len(phone) > 30:
        return None, "Phone must be 30 characters or fewer."
    if len(notes) > 1000:
        return None, "Notes must be 1000 characters or fewer."
    return {"name": name, "age": age, "sex": sex, "phone": phone, "notes": notes}, None


@app.route("/patients/new", methods=["POST"])
def patient_new():
    values, error = parse_patient_form()
    if error:
        flash(error, "error")
        return redirect(url_for("patients"))
    cursor = db().execute(
        "INSERT INTO patients (name, age, sex, phone, notes, created) VALUES (?,?,?,?,?,?)",
        (values["name"], values["age"], values["sex"], values["phone"],
         values["notes"], now()),
    )
    record_activity(cursor.lastrowid, values["name"], "patient_created", "Patient record created.")
    db().commit()
    flash(f"Patient '{values['name']}' added.", "ok")
    return redirect(url_for("patients"))


@app.route("/patients/<int:pid>/edit", methods=["GET", "POST"])
def patient_edit(pid):
    patient = db().execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    if patient is None:
        abort(404)

    form_vals = dict(patient)
    if request.method == "POST":
        form_vals.update(request.form.to_dict())
        values, error = parse_patient_form()
        if error:
            return render_template("patient_edit.html", p=patient, form_vals=form_vals,
                                   error=error), 400
        changed_fields = [
            field for field in ("name", "age", "sex", "phone", "notes")
            if patient[field] != values[field]
        ]
        db().execute(
            "UPDATE patients SET name=?, age=?, sex=?, phone=?, notes=? WHERE id=?",
            (values["name"], values["age"], values["sex"], values["phone"],
             values["notes"], pid),
        )
        if changed_fields:
            record_activity(
                pid, values["name"], "patient_updated",
                f"Changed fields: {', '.join(changed_fields)}.",
            )
        db().commit()
        flash(f"Patient '{values['name']}' updated.", "ok")
        return redirect(url_for("patient_detail", pid=pid))

    return render_template("patient_edit.html", p=patient, form_vals=form_vals, error=None)


@app.route("/patients/<int:pid>")
def patient_detail(pid):
    p = db().execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    if p is None:
        flash("Patient not found.", "error")
        return redirect(url_for("patients"))
    preds = db().execute("SELECT * FROM predictions WHERE patient_id=? ORDER BY id DESC", (pid,)).fetchall()
    events = db().execute(
        "SELECT * FROM activity_log WHERE patient_id=? ORDER BY id DESC LIMIT 50", (pid,)
    ).fetchall()
    patient_appointments = db().execute(
        """SELECT a.*, v.notes AS visit_notes, v.follow_up_notes,
                  follow_up.scheduled_at AS follow_up_at
           FROM appointments a LEFT JOIN visits v ON v.appointment_id = a.id
           LEFT JOIN appointments follow_up ON follow_up.id = v.follow_up_appointment_id
           WHERE a.patient_id=? ORDER BY a.scheduled_at DESC""",
        (pid,),
    ).fetchall()
    by_model = {key: [] for key in PREDICTORS}
    for prediction in preds:
        by_model[prediction["model"]].append(prediction)

    trends = []
    for model, history in by_model.items():
        if len(history) < 2:
            continue
        latest, previous = history[0], history[1]
        change = round(latest["score"] - previous["score"], 1)
        direction = "increased" if change > 0 else "decreased" if change < 0 else "unchanged"
        trends.append({
            "model": model,
            "title": PREDICTORS[model]["title"],
            "latest": latest["score"],
            "previous": previous["score"],
            "change": abs(change),
            "direction": direction,
        })
    return render_template("patient.html", p=p, preds=preds, trends=trends, events=events,
                           predictors=PREDICTORS, json=json,
                           appointments=patient_appointments)


@app.route("/patients/<int:pid>/summary.pdf")
def patient_summary_pdf(pid):
    patient = db().execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    if patient is None:
        abort(404)
    predictions = db().execute(
        "SELECT * FROM predictions WHERE patient_id=? ORDER BY id DESC", (pid,)
    ).fetchall()

    output = io.BytesIO()
    styles = getSampleStyleSheet()
    story = [
        Paragraph("MediML — Patient Visit Summary", styles["Title"]),
        Spacer(1, 12),
        Paragraph(f"<b>Patient:</b> {escape(patient['name'])}", styles["Normal"]),
        Paragraph(f"<b>Patient ID:</b> {patient['id']}", styles["Normal"]),
        Paragraph(f"<b>Age:</b> {patient['age'] if patient['age'] is not None else '—'}"
                  f" &nbsp; <b>Sex:</b> {escape(patient['sex'] or '—')}", styles["Normal"]),
        Paragraph(f"<b>Phone:</b> {escape(patient['phone'] or '—')}", styles["Normal"]),
        Paragraph(f"<b>Added:</b> {escape(patient['created'])}", styles["Normal"]),
        Paragraph("<b>Notes</b>", styles["Heading2"]),
        Paragraph(escape(patient["notes"] or "No notes.").replace("\n", "<br/>"), styles["Normal"]),
        Spacer(1, 14),
        Paragraph("Assessment History", styles["Heading2"]),
    ]
    table_rows = [["Date", "Model", "Score", "Risk level", "Inputs"]]
    for record in predictions:
        title = PREDICTORS.get(record["model"], {}).get("title", record["model"])
        inputs = json.loads(record["inputs"])
        input_text = "<br/>".join(
            f"{escape(str(key))}: {escape(str(value))}" for key, value in inputs.items()
        )
        table_rows.append([
            Paragraph(escape(record["created"]), styles["BodyText"]),
            Paragraph(escape(title), styles["BodyText"]),
            Paragraph(escape(str(record["score"])), styles["BodyText"]),
            Paragraph(escape(record["level"]), styles["BodyText"]),
            Paragraph(input_text, styles["BodyText"]),
        ])
    if len(table_rows) == 1:
        table_rows.append(["—", "No saved assessments", "—", "—", "—"])
    history = Table(
        table_rows, repeatRows=1,
        colWidths=[0.9 * inch, 1.45 * inch, 0.55 * inch, 0.8 * inch, 2.8 * inch],
    )
    history.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c5d1d8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7f9")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([
        history,
        Spacer(1, 12),
        Paragraph(
            "Educational decision-support demo only. Not a medical device and not a substitute "
            "for professional clinical judgement.",
            styles["Italic"],
        ),
    ])
    document = SimpleDocTemplate(
        output, pagesize=letter, title="MediML Patient Visit Summary",
        author="MediML", rightMargin=0.5 * inch, leftMargin=0.5 * inch,
        topMargin=0.5 * inch, bottomMargin=0.5 * inch,
    )
    document.build(story)
    response = Response(output.getvalue(), mimetype="application/pdf")
    response.headers["Content-Disposition"] = f"attachment; filename=patient-{pid}-summary.pdf"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/patients/<int:pid>/delete", methods=["POST"])
def patient_delete(pid):
    patient = db().execute("SELECT id, name FROM patients WHERE id=?", (pid,)).fetchone()
    if patient is None:
        abort(404)
    prediction_count = db().execute(
        "SELECT COUNT(*) FROM predictions WHERE patient_id=?", (pid,)
    ).fetchone()[0]
    record_activity(
        pid, patient["name"], "patient_deleted",
        f"Patient record deleted with {prediction_count} saved assessment(s).",
    )
    db().execute("DELETE FROM patients WHERE id=?", (pid,))
    db().commit()
    flash("Patient and their prediction history deleted.", "ok")
    return redirect(url_for("patients"))


def parse_inputs(spec):
    values = []
    for name, label, _d, _s, lo, hi, _h in spec:
        raw = request.form.get(name, "").strip()
        try:
            v = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"'{label}' must be a number.")
        if not np.isfinite(v) or v < lo or v > hi:
            raise ValueError(f"'{label}' must be between {lo} and {hi}.")
        values.append(v)
    return values


@app.route("/predict/<model>", methods=["GET", "POST"])
def predict(model):
    cfg = PREDICTORS.get(model)
    if cfg is None:
        abort(404)
    all_patients = db().execute("SELECT id, name FROM patients ORDER BY name").fetchall()
    result, form_vals = None, {}
    selected = request.args.get("patient", type=int)
    if request.method == "POST":
        form_vals = request.form.to_dict()
        try:
            raw_patient_id = request.form.get("patient_id", "").strip()
            if raw_patient_id:
                try:
                    selected = int(raw_patient_id)
                except ValueError:
                    raise ValueError("Select a valid patient.")
                if db().execute("SELECT 1 FROM patients WHERE id=?", (selected,)).fetchone() is None:
                    raise ValueError("The selected patient does not exist.")
            else:
                selected = None
            values = parse_inputs(cfg["spec"])
            result = cfg["fn"](values)
            if selected:
                db().execute(
                    "INSERT INTO predictions (patient_id, model, inputs, score, level, label, created) VALUES (?,?,?,?,?,?,?)",
                    (selected, model, json.dumps(dict(zip([s[0] for s in cfg["spec"]], values))),
                     result["score"], result["level"], result["label"], now()))
                patient_name = db().execute(
                    "SELECT name FROM patients WHERE id=?", (selected,)
                ).fetchone()["name"]
                record_activity(
                    selected, patient_name, "assessment_saved",
                    f"{cfg['title']} saved: {result['level']} risk, score {result['score']}.",
                )
                db().commit()
                result["saved"] = True
        except ValueError as e:
            flash(str(e), "error")
    return render_template("predict.html", model=model, cfg=cfg, patients=all_patients,
                           result=result, form_vals=form_vals, selected=selected)


@app.route("/models")
def model_info():
    info = {k: get_model(k)["metrics"] for k in PREDICTORS}
    return render_template("models.html", info=info, predictors=PREDICTORS)


# --------------------------------------------------------------------------
# JSON API
# --------------------------------------------------------------------------
@app.route("/api/predict/<model>", methods=["POST"])
def api_predict(model):
    cfg = PREDICTORS.get(model)
    if cfg is None:
        return jsonify(error="unknown model", models=list(PREDICTORS)), 404
    if not request.is_json:
        return jsonify(error="request body must be JSON"), 400
    try:
        data = request.get_json()
    except BadRequest:
        return jsonify(error="invalid JSON body"), 400
    if not isinstance(data, dict):
        return jsonify(error="JSON body must be an object"), 400
    try:
        values = []
        for name, label, _d, _s, lo, hi, _h in cfg["spec"]:
            if name not in data:
                return jsonify(error=f"missing field {name}", fields=[s[0] for s in cfg["spec"]]), 400
            raw = data[name]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"{label} must be a number.")
            v = float(raw)
            if not np.isfinite(v) or v < lo or v > hi:
                raise ValueError(f"{label} must be between {lo} and {hi}.")
            values.append(v)
    except (OverflowError, TypeError, ValueError) as e:
        return jsonify(error=str(e)), 400
    return jsonify(cfg["fn"](values))


init_db()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="127.0.0.1", port=5000)
