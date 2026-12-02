# MediML

MediML is a Flask-based medical-management demo with patient records, appointments, visit notes, activity history, and ML-assisted tumour and diabetes assessments. It uses a local SQLite database and scikit-learn models.

> **Important:** This is an educational decision-support demo, not a medical device. Its predictions are not a diagnosis and must not replace professional clinical judgement. The app has no user authentication; keep it on a trusted local machine and do not expose it to a public or untrusted network.

## Features

- Patient records, searchable patient lists, CSV export, and printable PDF visit summaries.
- Appointment scheduling, visit notes, and follow-up appointments.
- Saved assessments, patient assessment history, and activity history.
- Tumour malignancy screening using a Random Forest trained on the Wisconsin Diagnostic Breast Cancer dataset.
- Diabetes progression estimates using a Gradient Boosting regressor trained on scikit-learn's diabetes dataset.
- A JSON prediction API and pages showing model metrics and feature importances.
- SQLite database backup and restore commands.

## Requirements

- Python 3.9 or later
- pip

Python package dependencies are listed in [`requirements.txt`](requirements.txt).

## Installation

From this directory (the one containing `app.py`), create and activate a virtual environment, then install the dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On macOS or Linux, activate the environment with:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run the app

```bash
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). The app creates or updates `medml.db` beside `app.py` when it starts. The supplied model files are in `models/`. If either model file is missing, the app trains the models when they are first needed.

To retrain both models explicitly:

```bash
python train.py
```

Training uses datasets provided by scikit-learn. If those datasets are not already available in its local cache, scikit-learn may need internet access to retrieve them.

## JSON prediction API

Send a JSON object containing every feature for the selected model to `POST /api/predict/<model>`. Valid model names are `tumor` and `diabetes`; values must be numeric and within the ranges shown on the corresponding form.

Tumour screening example:

```bash
curl -X POST http://127.0.0.1:5000/api/predict/tumor \
  -H "Content-Type: application/json" \
  -d '{"mean radius":20,"mean texture":22,"mean perimeter":132,"mean area":1300,"mean smoothness":0.105,"mean compactness":0.16,"mean concavity":0.2,"mean concave points":0.11}'
```

Diabetes assessment requires these fields: `age`, `sex`, `bmi`, `bp`, `s1`, `s2`, `s3`, and `s6`. The accepted `sex` values are `1` and `2`, consistent with the training dataset.

The API returns a score, unit, risk level, and label. For diabetes, the score is a model-estimated disease-progression index—not a probability or a diagnosis. For tumour screening, it is the model's estimated malignant probability.

## Database backup and restore

Create a backup in the default private backup directory (`~/.medml/backups/`):

```bash
flask --app app backup-db
```

Or choose a destination:

```bash
flask --app app backup-db --output path/to/backup.db
```

Restore a backup after confirmation:

```bash
flask --app app restore-db --input path/to/backup.db
```

To skip the confirmation prompt, add `--yes`. Restore first creates a safety backup of the current database.

## Run tests

From this directory:

```bash
python -m unittest discover -s tests -v
```

## Project layout

```text
app.py                 Flask routes, database setup, and prediction API
train.py               Model training
medml.db               SQLite patient and assessment database
models/                Serialized tumour and diabetes models
templates/             Jinja templates for the web interface
tests/                 Application tests
requirements.txt       Python dependencies
```
