from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.platypus import (
    BaseDocTemplate, Frame, Image, ListFlowable, ListItem, PageBreak,
    PageTemplate, Paragraph, Preformatted, Spacer, Table, TableStyle, Flowable,
)
from reportlab.platypus.tableofcontents import TableOfContents


BASE = Path(__file__).resolve().parent
OUTPUT = BASE / "MediML_Project_Report.pdf"

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(
    name="CoverTitle", parent=styles["Title"], fontName="Times-Bold",
    fontSize=27, leading=33, textColor=colors.black,
    alignment=TA_CENTER, spaceAfter=16,
))
styles.add(ParagraphStyle(
    name="CoverSub", parent=styles["Normal"], fontName="Times-Roman",
    fontSize=11.5, leading=17,
    textColor=colors.black, alignment=TA_CENTER,
))
styles.add(ParagraphStyle(
    name="CoverDetail", parent=styles["BodyText"], fontName="Times-Roman",
    fontSize=10.5, leading=13.5, textColor=colors.black,
    alignment=TA_CENTER, spaceAfter=0,
))
styles.add(ParagraphStyle(
    name="Section", parent=styles["Heading1"], fontName="Times-Bold",
    fontSize=15, leading=18, textColor=colors.black,
    spaceBefore=8, spaceAfter=8, keepWithNext=True,
))
styles.add(ParagraphStyle(
    name="Subsection", parent=styles["Heading2"], fontName="Times-Bold",
    fontSize=12, leading=15, textColor=colors.black,
    spaceBefore=8, spaceAfter=5, keepWithNext=True,
))
styles.add(ParagraphStyle(
    name="SubSubsection", parent=styles["Heading3"], fontName="Times-Bold",
    fontSize=10.5, leading=14, textColor=colors.black,
    spaceBefore=6, spaceAfter=4, keepWithNext=True,
))
styles.add(ParagraphStyle(
    name="IndexHeading", parent=styles["Heading1"], fontName="Times-Bold",
    fontSize=13, leading=16, textColor=colors.black,
    alignment=TA_CENTER, spaceAfter=8, keepWithNext=True,
))
styles.add(ParagraphStyle(
    name="BodyReport", parent=styles["BodyText"], fontName="Times-Roman",
    fontSize=9.5, leading=12, textColor=colors.black,
    alignment=TA_LEFT, spaceAfter=6,
))
styles.add(ParagraphStyle(
    name="Caption", parent=styles["Normal"], fontName="Times-Roman",
    fontSize=9.5, leading=12, textColor=colors.black,
    alignment=TA_CENTER, spaceBefore=4, spaceAfter=8,
))
styles.add(ParagraphStyle(
    name="SourceCode", parent=styles["Code"], fontName="Courier",
    fontSize=8.5, leading=9.5, textColor=colors.HexColor("#1E293B"),
    leftIndent=3, rightIndent=3, borderPadding=2,
    borderWidth=0.4, borderColor=colors.HexColor("#B6C5C9"),
    backColor=colors.HexColor("#F5F7F8"), spaceAfter=7,
))


def P(text, style="BodyReport"):
    return Paragraph(text, styles[style])


def H(text, level=1):
    name = "Section" if level == 1 else "Subsection" if level == 2 else "SubSubsection"
    p = Paragraph(text, styles[name])
    p._toc_level = level - 1
    p._toc_text = text
    return p


def bullets(items, compact=False):
    return ListFlowable(
        [ListItem(P(item, "BodyReport"), leftIndent=9) for item in items],
        bulletType="bullet", start="circle", leftIndent=16,
        bulletFontName="Times-Roman", bulletFontSize=7,
        bulletColor=colors.black,
        spaceAfter=3 if compact else 7,
    )


def report_table(
    headers, rows, widths=None, font=8.2, body_style="BodyReport", h_align="LEFT"
):
    data = []
    if headers is not None:
        data.append([P(str(v), body_style) for v in headers])
    data.extend([[P(str(v), body_style) for v in row] for row in rows])
    table_styles = [
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.black),
        ("FONTSIZE", (0, 0), (-1, -1), font),
        ("LEADING", (0, 0), (-1, -1), font + 3),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.black),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if headers is not None:
        table_styles.append(("FONTNAME", (0, 0), (-1, 0), "Times-Bold"))
    t = Table(
        data,
        colWidths=widths,
        repeatRows=1 if headers is not None else 0,
        hAlign=h_align,
    )
    t.setStyle(TableStyle(table_styles))
    return t


class MediMLDocTemplate(BaseDocTemplate):
    def __init__(self, filename, **kwargs):
        super().__init__(filename, **kwargs)
        frame = Frame(
            self.leftMargin, self.bottomMargin,
            self.width, self.height,
            id="normal",
        )
        self.addPageTemplates(PageTemplate(id="main", frames=frame, onPage=header_footer))

    def afterFlowable(self, flowable):
        if hasattr(flowable, "_toc_level"):
            text = flowable._toc_text
            level = flowable._toc_level
            key = f"h{level}-{self.seq.nextf('heading')}"
            flowable._bookmarkName = key
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, level=level, closed=False)
            self.notify("TOCEntry", (level, text, self.page, key))
            PAGE_MAP[text] = self.page


def header_footer(canvas, doc):
    canvas.saveState()
    page = canvas.getPageNumber()
    canvas.setStrokeColor(colors.black)
    canvas.setLineWidth(0.9)
    canvas.rect(
        0.28 * inch,
        0.28 * inch,
        A4[0] - 0.56 * inch,
        A4[1] - 0.56 * inch,
        stroke=1, fill=0,
    )
    canvas.setLineWidth(0.55)
    inset = 4
    canvas.rect(
        0.28 * inch + inset,
        0.28 * inch + inset,
        A4[0] - 0.56 * inch - 2 * inset,
        A4[1] - 0.56 * inch - 2 * inset,
        stroke=1, fill=0,
    )
    canvas.setFont("Times-Roman", 9)
    canvas.setFillColor(colors.black)
    canvas.drawCentredString(A4[0] / 2, 0.36 * inch, str(page))
    canvas.restoreState()


PAGE_MAP = {}

try:
    from pypdf import PdfReader
    if OUTPUT.exists():
        reader = PdfReader(str(OUTPUT))
        lookup = {
            "1. Abstract": "1. Abstract",
            "2. Introduction": "2. Introduction",
            "2.1 Background of the Project": "2.1 Background",
            "2.2 Problem Statement": "2.2 Problem Statement",
            "2.3 Scope of the Study": "2.3 Scope",
            "3. Aim and Objectives": "3. Aim",
            "3.1 Aim": "3.1 Aim",
            "3.2 Objectives": "3.2 Objectives",
            "4. Requirements": "4. Requirements",
            "4.1 Software Requirements": "4.1 Software",
            "4.2 Hardware Requirements": "4.2 Hardware",
            "4.3 Installation and Execution": "4.3 Installation",
            "5. Theory": "5. Theory",
            "5.1 Existing System": "5.1 Existing",
            "5.2 Proposed System": "5.2 Proposed",
            "5.3 System Architecture": "5.3 System Architecture",
            "5.4 Database Design": "5.4 Database",
            "6. Methodology": "6. Methodology",
            "6.1 Core Modules": "6.1 Core Modules",
            "6.2 Machine-Learning Module": "6.2 Machine-Learning",
            "6.2.1 Dataset and Feature Preparation": "6.2.1 Dataset",
            "7. Implementation: Code and Output": "7. Implementation",
            "7.1 Implementation Details": "7.1 Implementation",
            "7.1.3 Input Validation": "7.1.3 Input Validation",
            "7.2 Testing and Execution Output": "7.2 Testing",
            "7.4 Main Project Code Files": "7.4 Main Project Code Files",
            "7.5 Browser Interface Screenshots": "7.5 Browser",
            "8. Results and Discussion": "8. Results",
            "8.1 Tumour Results": "8.1 Tumour",
            "8.2 Diabetes Results": "8.2 Diabetes",
            "8.3 System Results and Limitations": "8.3 System",
            "9. Conclusion": "9. Conclusion",
            "10. Future Scope": "10. Future Scope",
            "11. References": "11. References",
        }
        for exact_heading, heading_fragment in lookup.items():
            for page_number, page in enumerate(reader.pages[2:], start=3):
                text = page.extract_text() or ""
                if heading_fragment in text:
                    PAGE_MAP[exact_heading] = page_number
                    break
except Exception:
    pass


class IndexEntry(Flowable):
    def __init__(self, number, title, heading_text):
        super().__init__()
        self.number = number
        self.title = title
        self.heading_text = heading_text
        self.width = 7.15 * inch
        self.height = 22 if "." not in number else 20
        self._page_map_before_build = {}

    def isIndexing(self):
        return 1

    def beforeBuild(self):
        self._page_map_before_build = PAGE_MAP.copy()

    def afterBuild(self):
        pass

    def notify(self, kind, stuff):
        pass

    def isSatisfied(self):
        return self._page_map_before_build == PAGE_MAP

    def wrap(self, availWidth, availHeight):
        self.width = min(self.width, availWidth)
        return self.width, self.height

    def draw(self):
        canvas = self.canv
        indent = 18 if "." in self.number else 0
        label = f"{self.number}. {self.title}" if "." not in self.number else f"{self.number} {self.title}"
        page = PAGE_MAP.get(self.heading_text, "")
        canvas.saveState()
        canvas.setFillColor(colors.black)
        label_font = "Times-Bold" if "." not in self.number else "Times-Roman"
        label_size = 11.5 if "." not in self.number else 10
        canvas.setFont(label_font, label_size)
        baseline = 5
        canvas.drawString(indent, baseline, label)
        label_end = indent + canvas.stringWidth(label, label_font, label_size)
        page_text = str(page)
        canvas.setFont("Times-Bold", 10)
        page_width = canvas.stringWidth(page_text, "Times-Bold", 10)
        page_x = self.width - page_width
        if page_x - label_end > 12:
            canvas.setStrokeColor(colors.black)
            canvas.setLineWidth(0.45)
            canvas.setDash(1, 2)
            canvas.line(label_end + 5, baseline + 2, page_x - 5, baseline + 2)
            canvas.setDash()
        canvas.setFillColor(colors.black)
        canvas.drawRightString(self.width, baseline, page_text)
        canvas.restoreState()


story = []

# Cover
story.extend([
    Spacer(1, 0.8 * inch),
    P("MEDIML", "CoverTitle"),
    P("MEDICAL MANAGEMENT AND<br/>ML-ASSISTED SCREENING SYSTEM", "CoverTitle"),
    Spacer(1, 0.15 * inch),
    P("A detailed laboratory project report", "CoverSub"),
    Spacer(1, 0.55 * inch),
])
story.append(report_table(
    None,
    [
        ("Project title", "MediML: Medical Management and ML-Assisted Screening"),
        ("Application", "Patient records, appointments, visits, assessments and reporting"),
        ("Technology", "Python 3.12, Flask 3.1, SQLite, scikit-learn, ReportLab"),
        ("Submitted by", "Riyanshi Biyani"),
        ("Roll number", "25I5096"),
        ("Semester / Year", "5th Semester / 3rd Year"),
        ("Department", "Information Technology"),
        ("Institution", "Institute of Engineering & Technology, DAVV"),
        ("Submitted to", "Jayesh Yadav Sir"),
        ("Academic year", "2026-2027"),
    ],
    widths=[1.55 * inch, 4.65 * inch],
    body_style="CoverDetail",
    h_align="CENTER",
))
story.extend([Spacer(1, 0.6 * inch), PageBreak()])

# Front matter
story.append(P("INDEX", "IndexHeading"))
styles.add(ParagraphStyle(
    name="IndexLine", parent=styles["BodyText"], fontName="Times-Roman",
    fontSize=10.5, leading=13.5, textColor=colors.HexColor("#263238"),
    leftIndent=0, firstLineIndent=0, spaceAfter=2,
))
index_lines = [
    ("1", "Abstract", "1. Abstract"),
    ("2", "Introduction", "2. Introduction"),
    ("2.1", "Background of the Project", "2.1 Background of the Project"),
    ("2.2", "Problem Statement", "2.2 Problem Statement"),
    ("2.3", "Scope of the Study", "2.3 Scope of the Study"),
    ("3", "Aim and Objectives", "3. Aim and Objectives"),
    ("3.1", "Aim", "3.1 Aim"),
    ("3.2", "Objectives", "3.2 Objectives"),
    ("4", "Requirements", "4. Requirements"),
    ("4.1", "Software Requirements", "4.1 Software Requirements"),
    ("4.2", "Hardware Requirements", "4.2 Hardware Requirements"),
    ("4.3", "Installation and Execution", "4.3 Installation and Execution"),
    ("5", "Theory", "5. Theory"),
    ("5.1", "Existing System", "5.1 Existing System"),
    ("5.2", "Proposed System", "5.2 Proposed System"),
    ("5.3", "System Architecture", "5.3 System Architecture"),
    ("5.4", "Database Design", "5.4 Database Design"),
    ("6", "Methodology", "6. Methodology"),
    ("6.1", "Core Modules", "6.1 Core Modules"),
    ("6.2", "Machine-Learning Module", "6.2 Machine-Learning Module"),
    ("6.3", "Data and Feature Preparation", "6.2.1 Dataset and Feature Preparation"),
    ("7", "Implementation: Code and Output", "7. Implementation: Code and Output"),
    ("7.1", "Project Structure", "7.1 Implementation Details"),
    ("7.2", "Input, Model and Security Implementation", "7.1.3 Input Validation"),
    ("7.3", "Testing and Execution Output", "7.2 Testing and Execution Output"),
    ("7.4", "Main Project Code Files", "7.4 Main Project Code Files"),
    ("7.5", "Browser Interface Screenshots", "7.5 Browser Interface Screenshots"),
    ("8", "Results and Discussion", "8. Results and Discussion"),
    ("8.1", "Tumour Results", "8.1 Tumour Results"),
    ("8.2", "Diabetes Results", "8.2 Diabetes Results"),
    ("8.3", "System and Limitations", "8.3 System Results and Limitations"),
    ("9", "Conclusion", "9. Conclusion"),
    ("10", "Future Scope", "10. Future Scope"),
    ("11", "References", "11. References"),
]
for number, title, heading_text in index_lines:
    story.append(IndexEntry(number, title, heading_text))
story.append(PageBreak())

story.append(H("1. Abstract", 1))
story.append(P(
    "MediML is a locally hosted, browser-based medical management and machine-learning "
    "laboratory application. It integrates patient registration and maintenance, "
    "appointment scheduling, visit-note management, assessment history, activity logging, "
    "CSV and PDF export, database backup and restore, and two educational prediction modules."
))
story.append(P(
    "The tumour module applies a Random Forest classifier to eight mean nucleus "
    "measurements from the Wisconsin Diagnostic Breast Cancer dataset. The diabetes "
    "module applies a Gradient Boosting Regressor to scikit-learn's diabetes progression "
    "dataset. A hold-out test produced 94.74% accuracy and 99.01% ROC-AUC for tumour "
    "classification. It produced R² 0.3828 and MAE 45.89 for diabetes progression."
))
story.append(P(
    "The system is implemented using Python Flask and SQLite. Browser forms use Jinja "
    "templates and CSRF protection. JSON prediction endpoints provide direct programmatic "
    "access. Automated unittest coverage verifies patient, appointment, visit, assessment, "
    "PDF, mobile-layout, backup and restore behaviours. MediML is a software and ML "
    "demonstration only; it must not be treated as a clinically validated system."
))

story.append(H("2. Introduction", 1))
story.append(H("2.1 Background of the Project", 2))
story.append(P(
    "Medical software must keep administrative information ordered, retain a clear "
    "history of clinical encounters, and present predictive results with careful context. "
    "MediML demonstrates these concerns in a single small application. It combines basic "
    "healthcare workflow functions with machine-learning examples instead of treating the "
    "model as an isolated notebook experiment."
))
story.append(H("2.2 Problem Statement", 2))
story.append(P(
    "Spreadsheet-based records and separate notebook experiments provide no integrated "
    "trace from a patient record to an appointment, a visit note, or a saved model result. "
    "The project therefore requires a web application that supports CRUD operations, "
    "workflow state, relational storage, validation, model inference, output history and "
    "portable reporting."
))
story.append(H("2.3 Scope of the Study", 2))
story.append(bullets([
    "Local patient and assessment management.",
    "Supervised classification and regression demonstrations.",
    "Browser and JSON interfaces.",
    "SQLite persistence and database backup/restore.",
    "Automated laboratory testing and report generation.",
]))
story.append(P(
    "<b>Out of scope:</b> clinical certification, diagnosis, e-prescription, billing, "
    "insurance, electronic health-record interoperability, user authentication and live "
    "hospital deployment."
))

story.append(H("3. Aim and Objectives", 1))
story.append(H("3.1 Aim", 2))
story.append(P(
    "To design and implement an educational Flask application that combines patient "
    "management with interpretable tumour screening and diabetes progression models."
))
story.append(H("3.2 Objectives", 2))
story.append(bullets([
    "Implement patient search, creation, editing, viewing and deletion.",
    "Schedule appointments and record notes and follow-up appointments.",
    "Integrate Random Forest and Gradient Boosting estimators.",
    "Validate browser forms and JSON API payloads.",
    "Save predictions and audit patient lifecycle events.",
    "Generate CSV exports, PDF summaries and database backups.",
    "Verify behaviour with automated tests.",
]))

story.append(H("4. Requirements", 1))
story.append(H("4.1 Software Requirements", 2))
story.append(report_table(
    ["Category", "Requirement", "Purpose"],
    [
        ("Operating system", "Windows 10/11 or compatible OS", "Development and local execution"),
        ("Language", "Python 3.9 or later", "Application, ML and CLI implementation"),
        ("Web framework", "Flask 3.0 or later", "Routing, forms, templates and JSON API"),
        ("Database", "SQLite", "Relational local storage"),
        ("Machine learning", "scikit-learn 1.4 or later", "Datasets, estimators and metrics"),
        ("Model format", "joblib", "Model and metadata serialisation"),
        ("PDF generator", "ReportLab", "Patient summaries and project report"),
        ("Numerics", "NumPy", "Arrays and quartile operations"),
        ("Front end", "HTML, CSS, Jinja2", "Responsive browser interface"),
    ],
    widths=[1.25 * inch, 2.15 * inch, 2.8 * inch],
))
story.append(H("4.2 Hardware Requirements", 2))
story.append(P(
    "A standard desktop or laptop with at least 4 GB RAM and 1 GB free disk space is "
    "sufficient. Training is lightweight on the supplied public datasets. A network "
    "connection is only needed for first-time package installation or uncached dataset access."
))
story.append(H("4.3 Installation and Execution", 2))
story.append(P("<b>From the project directory:</b>"))
story.append(report_table(
    ["Step", "Command"],
    [
        ("Create environment", "py -m venv venv"),
        ("Activate", ".\\venv\\Scripts\\Activate.ps1"),
        ("Install packages", "python -m pip install -r requirements.txt"),
        ("Run application", "python app.py"),
        ("Open browser", "http://127.0.0.1:5000"),
        ("Retrain models", "python train.py"),
        ("Run tests", "python -m unittest discover -s tests -v"),
    ],
    widths=[1.55 * inch, 4.65 * inch],
))

story.append(H("5. Theory", 1))
story.append(H("5.1 Existing System", 2))
story.append(P(
    "The existing approach, when represented only by standalone notebooks or forms, "
    "usually separates data entry from model execution. Results may not be linked to a "
    "patient, appointments may not have state, and database backups may be manual."
))
story.append(H("5.2 Proposed System", 2))
story.append(P(
    "MediML provides one Flask application where templates, routes, SQLite, model bundles "
    "and reporting operate together. The proposed system validates data at boundaries, "
    "stores explicit assessment records, enables filtering and exports, and keeps a "
    "timestamped event log."
))
story.append(report_table(
    ["Feature", "Existing practice", "MediML implementation"],
    [
        ("Patient data", "Spreadsheet or standalone form", "SQLite patient table and CRUD routes"),
        ("Appointments", "Manual calendar", "Relational appointment and visit workflow"),
        ("Prediction", "Separate notebook", "Serialized model and browser/JSON inference"),
        ("Output", "Console or spreadsheet", "Stored history, CSV and PDF"),
        ("Recovery", "Manual copy", "Validated CLI backup and restore"),
        ("Verification", "Informal checks", "14 unittest cases"),
    ],
    widths=[1.15 * inch, 2.15 * inch, 2.9 * inch],
))

story.append(H("5.3 System Architecture", 2))
story.append(H("5.3.1 Architecture Overview", 3))
story.append(report_table(
    ["Layer", "Technology", "Responsibilities"],
    [
        ("Presentation", "HTML, CSS, Jinja2", "Navigation, forms, tables, validation messages"),
        ("Application", "Flask routes", "Requests, sessions, CSRF, business rules"),
        ("Persistence", "SQLite", "Patient, prediction, appointment, visit and activity data"),
        ("ML", "scikit-learn, joblib", "Training, serialization, inference and metrics"),
        ("Reporting", "CSV, ReportLab", "Exports and printable summaries"),
    ],
    widths=[1.15 * inch, 1.55 * inch, 3.5 * inch],
))
story.append(H("5.3.2 Request and Prediction Flow", 3))
story.append(bullets([
    "The browser sends a GET or POST request to Flask.",
    "The browser-form middleware validates the CSRF token.",
    "The route parses and validates the payload.",
    "The application loads the relevant joblib model bundle.",
    "The estimator receives an eight-value feature vector.",
    "The result is converted to a score, risk level and label.",
    "The route renders a page or returns JSON.",
    "When saved, the score and original inputs are stored in SQLite.",
]))

story.append(H("5.4 Database Design", 2))
story.append(H("5.4.1 Entity-Relationship Structure", 3))
story.append(report_table(
    ["Entity", "Primary purpose", "Relationships"],
    [
        ("patients", "Administrative and demographic record", "One-to-many with predictions, appointments and visits"),
        ("predictions", "Model inputs and output", "Many predictions belong to one patient"),
        ("appointments", "Scheduled encounter state", "Many appointments belong to one patient"),
        ("visits", "Notes and follow-up linkage", "One visit belongs to one appointment"),
        ("activity_log", "Timestamped lifecycle action", "Optional patient reference for audit history"),
    ],
    widths=[1.15 * inch, 2.45 * inch, 2.6 * inch],
))
story.append(H("5.4.2 Schema Description", 3))
story.append(report_table(
    ["Table", "Important columns", "Constraints / indexes"],
    [
        ("patients", "id, name, age, sex, phone, notes, created", "name NOT NULL"),
        ("predictions", "id, patient_id, model, inputs, score, level, label, created", "patient_id cascades on delete"),
        ("appointments", "id, patient_id, scheduled_at, reason, status, created, updated", "status CHECK constraint"),
        ("visits", "id, appointment_id, patient_id, notes, follow_up_notes, follow_up_appointment_id", "appointment_id UNIQUE"),
        ("activity_log", "id, patient_id, patient_name, action, details, created", "patient index"),
    ],
    widths=[1.15 * inch, 3.05 * inch, 2.0 * inch],
))
story.append(P(
    "SQLite foreign keys are enabled on every application connection with "
    "<b>PRAGMA foreign_keys = ON</b>. Patient deletion cascades to saved predictions, "
    "appointments and visits. Follow-up appointment deletion uses SET NULL for the visit reference."
))

story.append(H("6. Methodology", 1))
story.append(H("6.1 Core Modules", 2))
core_modules = [
    ("6.1.1 Dashboard", "The dashboard reports patient count, assessment count, high-risk count, risk-level distribution, recent predictions and upcoming appointments."),
    ("6.1.2 Patient Management", "Patient records support search, creation, editing, viewing, deletion and printable PDF export. Private notes are stored in patients but are not written into activity details."),
    ("6.1.3 Appointment Module", "The system schedules appointments and supports Scheduled, Completed, Cancelled and No-show states."),
    ("6.1.4 Visit-Note Module", "Each appointment can have a single visit record containing encounter notes and optional follow-up instructions."),
    ("6.1.5 Assessment History", "Assessment queries combine patient search, model, risk level and date-range filters."),
    ("6.1.6 Activity Log", "Patient creation, updates, assessments, appointment changes and deletions produce timestamped events."),
    ("6.1.7 Export Module", "The patient list is exported to CSV and patient summaries are produced as PDF documents."),
    ("6.1.8 Backup and Restore Module", "CLI commands create a SQLite backup, validate integrity and required tables, and restore from a safety copy."),
]
for title, text in core_modules:
    story.append(H(title, 2))
    story.append(P(text))

story.append(H("6.2 Machine-Learning Module", 2))
story.append(H("6.2.1 Dataset and Feature Preparation", 3))
story.append(P(
    "The tumour dataset contains 569 diagnostic cases and 30 source measurements. MediML "
    "selects eight mean measurements. Target 0 is malignant and target 1 is benign."
))
story.append(report_table(
    ["Model", "Dataset", "Rows", "Features", "Target"],
    [
        ("Tumour", "Wisconsin Diagnostic Breast Cancer", "569", "8 mean nucleus measurements", "Malignant / benign"),
        ("Diabetes", "scikit-learn diabetes", "442", "8 raw clinical variables", "Progression index"),
    ],
    widths=[1.05 * inch, 2.25 * inch, 0.65 * inch, 1.55 * inch, 1.7 * inch],
))
story.append(H("6.2.2 Tumour Classification", 3))
story.append(P(
    "A Random Forest combines many decision trees. It reduces overfitting compared with "
    "one deep tree and supplies class probabilities. MediML uses 300 trees, "
    "<b>min_samples_leaf=2</b>, an 80/20 stratified split and <b>random_state=42</b>. "
    "The malignant probability is taken from class 0."
))
story.append(report_table(
    ["Metric", "Result", "Meaning"],
    [
        ("Training rows", "455", "80% of 569 samples"),
        ("Test rows", "114", "20% held-out samples"),
        ("Accuracy", "94.74%", "Correct labels / test labels"),
        ("ROC-AUC", "99.01%", "Probability ranking quality"),
    ],
    widths=[1.55 * inch, 1.15 * inch, 3.5 * inch],
))
story.append(H("6.2.3 Tumour Feature Set", 3))
story.append(report_table(
    ["Feature", "Description"],
    [
        ("mean radius", "Mean distance from centre to perimeter"),
        ("mean texture", "Standard deviation of grey-scale values"),
        ("mean perimeter", "Mean nucleus perimeter"),
        ("mean area", "Mean nucleus area"),
        ("mean smoothness", "Local radius-length variation"),
        ("mean compactness", "Perimeter² / area − 1"),
        ("mean concavity", "Severity of concave portions"),
        ("mean concave points", "Number of concave contour points"),
    ],
    widths=[1.8 * inch, 4.4 * inch],
))
story.append(H("6.2.4 Diabetes Regression", 3))
story.append(P(
    "The diabetes module uses a Gradient Boosting Regressor with 200 estimators, "
    "learning rate 0.05, maximum depth 2, subsample 0.8 and <b>random_state=42</b>. "
    "It predicts a numerical disease-progression index for 442 cases."
))
story.append(report_table(
    ["Metric", "Result", "Interpretation"],
    [
        ("Training rows", "353", "80% of 442 samples"),
        ("Test rows", "89", "20% held-out samples"),
        ("R²", "0.3828", "Limited variance explained"),
        ("MAE", "45.89", "Average absolute prediction error"),
    ],
    widths=[1.55 * inch, 1.15 * inch, 3.5 * inch],
))
story.append(H("6.2.5 Risk-Level Mapping", 3))
story.append(report_table(
    ["Model", "Low", "Moderate", "High"],
    [
        ("Tumour", "< 30% malignant probability", "30% to < 70%", "≥ 70%"),
        ("Diabetes", "Below stored 25th percentile", "25th percentile to < 75th", "≥ 75th percentile"),
    ],
    widths=[1.15 * inch, 1.65 * inch, 1.65 * inch, 1.75 * inch],
))
story.append(P(
    "<b>Important:</b> the tumour thresholds and diabetes quartiles are interface labels "
    "for the laboratory demonstration. They are not clinical thresholds."
))

story.append(H("7. Implementation: Code and Output", 1))
story.append(H("7.1 Implementation Details", 2))
story.append(H("7.1.1 Project Structure", 3))
story.append(report_table(
    ["Path", "Purpose"],
    [
        ("app.py", "Flask application, routes, database, API and PDF generation"),
        ("train.py", "Dataset loading, model training and joblib export"),
        ("generate_report.py", "Detailed ReportLab report generation"),
        ("templates/", "Jinja pages for patient and ML workflows"),
        ("tests/test_app.py", "Unittest suite"),
        ("models/", "tumor.joblib and diabetes.joblib"),
        ("medml.db", "Runtime SQLite database"),
        ("requirements.txt", "Python dependencies"),
    ],
    widths=[1.55 * inch, 4.65 * inch],
))
story.append(H("7.1.2 Model Loading and Caching", 3))
story.append(P(
    "The first model request loads its joblib bundle into an in-memory dictionary. If "
    "the bundle is missing, the training module trains both models before loading the "
    "requested one."
))
story.append(H("7.1.3 Input Validation", 3))
story.append(P(
    "Browser forms require a matching CSRF token. API endpoints require every feature "
    "and reject missing fields, non-numeric values, infinities and values outside the "
    "feature range. Patient age is restricted to 0–120; text fields have limits."
))
story.append(H("7.1.4 Security and Privacy Controls", 3))
story.append(bullets([
    "Browser POSTs are protected with a session CSRF token.",
    "Session cookies are HTTP-only and SameSite=Lax.",
    "Secure cookies can be enabled with SESSION_COOKIE_SECURE=1.",
    "JSON API requests do not use browser CSRF validation.",
    "The application has no login or role system.",
    "MediML should be kept on a trusted local machine.",
]))

story.append(H("7.2 Testing and Execution Output", 2))
story.append(H("7.2.1 Testing Strategy", 3))
story.append(P(
    "Testing uses Python unittest with a temporary SQLite database. Each test class "
    "temporarily replaces DB_PATH and BACKUP_DIR so tests do not modify the real database."
))
story.append(report_table(
    ["Test area", "Representative cases"],
    [
        ("Access", "All major pages open; login and user routes do not exist"),
        ("Patients", "Creation, invalid age, editing and deletion"),
        ("Appointments", "Scheduling, status changes, validation"),
        ("Visits", "Visit notes, follow-up creation and cancellation"),
        ("Predictions", "Missing fields, invalid ranges and saved assessments"),
        ("Filters", "Combined patient/model/risk/date filters"),
        ("PDF and layout", "Valid PDF response and mobile CSS"),
        ("Backup", "Create, restore, duplicate, invalid and legacy database"),
        ("Activity", "Lifecycle events and private-note protection"),
    ],
    widths=[1.45 * inch, 4.75 * inch],
))
story.append(H("7.2.2 Verified Execution Output", 3))
story.append(P(
    "<b>Training command:</b> <font name='Courier'>python train.py</font><br/>"
    "<b>Test command:</b> <font name='Courier'>python -m unittest discover -s tests -v</font>"
))
story.append(report_table(
    ["Output", "Verified result"],
    [
        ("Tumour model", "accuracy 0.9474; roc_auc 0.9901; 455 train; 114 test"),
        ("Diabetes model", "R² 0.3828; MAE 45.89; 353 train; 89 test"),
        ("Test suite", "Ran 14 tests in 5.251 seconds; OK"),
    ],
    widths=[1.55 * inch, 4.65 * inch],
))
story.append(H("7.2.3 API Examples", 3))
story.append(P("<b>Model endpoint:</b> POST /api/predict/tumor"))
story.append(P(
    "{&quot;mean radius&quot;:20,&quot;mean texture&quot;:22,"
    "&quot;mean perimeter&quot;:132,&quot;mean area&quot;:1300,"
    "&quot;mean smoothness&quot;:0.105,&quot;mean compactness&quot;:0.16,"
    "&quot;mean concavity&quot;:0.2,&quot;mean concave points&quot;:0.11}",
    "SourceCode",
))
story.append(P(
    "Returned fields include <b>score</b>, <b>unit</b>, <b>level</b> and <b>label</b>. "
    "The tumour score is the estimated malignant probability in percent."
))

story.append(H("7.4 Main Project Code Files", 2))
story.append(P(
    "The complete main application and model-training source files are included below. "
    "The code is set in a monospaced font with preserved indentation for readability."
))

main_source_files = [
    (
        "7.4.1 app.py - Main Flask application",
        BASE / "app.py",
    ),
    (
        "7.4.2 train.py - Model training",
        BASE / "train.py",
    ),
]
for title, path in main_source_files:
    story.append(H(title, 3))
    source_lines = path.read_text(encoding="utf-8").expandtabs(4).splitlines()
    compact_lines = []
    for line in source_lines:
        if line.strip() or (compact_lines and compact_lines[-1].strip()):
            compact_lines.append(line.rstrip())
    code = "\n".join(compact_lines)
    story.append(Preformatted(code, styles["SourceCode"], maxLineLength=96))

story.append(PageBreak())
story.append(H("7.5 Browser Interface Screenshots", 2))
screens = [
    ("dashboard_report.png", "Figure 7.5.1 - Dashboard: patient, assessment and risk overview"),
    ("models_report.png", "Figure 7.5.2 - Models: complete held-out metrics and feature importance"),
    ("tumor_report.png", "Figure 7.5.3 - Tumour prediction form and sample profiles"),
    ("diabetes.png", "Figure 7.5.4 - Diabetes prediction output for the high-risk sample profile"),
]
for index, (filename, caption) in enumerate(screens):
    path = BASE / filename
    if path.exists():
        if index:
            story.append(PageBreak())
        story.append(H(caption, 2))
        im = Image(str(path))
        scale = min(
            (A4[0] - 1.3 * inch) / im.imageWidth,
            (7.5 * inch) / im.imageHeight,
        )
        im.drawWidth = im.imageWidth * scale
        im.drawHeight = im.imageHeight * scale
        im.hAlign = "CENTER"
        story.append(im)
        story.append(P(caption, "Caption"))

story.append(H("8. Results and Discussion", 1))
story.append(H("8.1 Tumour Results", 2))
story.append(P(
    "The tumour classifier achieved 94.74% accuracy and 99.01% ROC-AUC on 114 held-out "
    "test rows. The held-out result indicates strong ranking and classification performance "
    "on this public dataset. It is not a clinical validation."
))
story.append(H("8.2 Diabetes Results", 2))
story.append(P(
    "The diabetes regressor explained 38.28% of held-out target variance and had MAE "
    "45.89. These values indicate useful demonstration behaviour but a limited model. "
    "The application should not use the score as a diagnosis."
))
story.append(H("8.3 System Results and Limitations", 2))
story.append(P(
    "The 14-test suite verifies that the application maintains workflow integrity under "
    "normal and invalid requests. Temporary databases keep test behaviour isolated."
))

story.append(H("8.3.1 Limitations", 3))
story.append(bullets([
    "No authentication or role-based access control.",
    "The JSON API is unauthenticated.",
    "SQLite is not encrypted at rest.",
    "Public training datasets may not represent every population.",
    "No external or prospective clinical validation was performed.",
    "The diabetes estimate is a progression index, not a probability.",
    "No medical professional identity or signed audit trail is maintained.",
    "Backup files are not encrypted.",
    "The application is designed for trusted local use.",
]))

story.append(H("9. Conclusion", 1))
story.append(P(
    "MediML demonstrates an integrated Flask, SQLite and machine-learning laboratory "
    "system. It supports patient records, appointments, visits, assessments, activity "
    "history, PDF/CSV output, backup/restore and two model workflows. The tumour classifier "
    "achieved strong public-dataset test metrics, while the diabetes regressor had limited "
    "R² and must be interpreted cautiously. The project is complete for educational use "
    "and preserves clear limitations so that outputs are not mistaken for clinical diagnoses."
))

story.append(H("10. Future Scope", 1))
story.append(bullets([
    "Add authentication, roles and password protection.",
    "Protect the JSON API with scoped tokens.",
    "Encrypt sensitive fields or move to a production database.",
    "Add cross-validation, calibration, confidence intervals and subgroup analysis.",
    "Use external validation with privacy-reviewed data.",
    "Provide model explanations such as SHAP.",
    "Implement FHIR or HL7 interoperability.",
    "Add HTTPS deployment and security monitoring.",
    "Add clinical governance and regulatory review.",
]))

story.append(H("11. References", 1))
refs = [
    "Flask documentation: https://flask.palletsprojects.com/",
    "scikit-learn documentation: https://scikit-learn.org/",
    "Scikit-learn Wisconsin breast cancer dataset and API.",
    "Scikit-learn diabetes dataset documentation.",
    "SQLite documentation: https://sqlite.org/docs.html",
    "ReportLab documentation: https://www.reportlab.com/docs/",
    "Python unittest documentation: https://docs.python.org/3/library/unittest.html",
    "OWASP CSRF Prevention Cheat Sheet.",
]
story.append(bullets(refs))

schema = """CREATE TABLE IF NOT EXISTS patients (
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

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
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
);"""

doc = MediMLDocTemplate(
    str(OUTPUT),
    pagesize=A4,
    rightMargin=0.50 * inch,
    leftMargin=0.50 * inch,
    topMargin=0.58 * inch,
    bottomMargin=0.62 * inch,
    title="MediML Project Report",
    author="Riyanshi Biyani",
)
doc.multiBuild(story)
print(f"Created: {OUTPUT}")
