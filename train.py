"""Train the two ML models used by the Medical Management System.

Models
------
1. tumor    - RandomForest classifier (Wisconsin breast cancer dataset, 8 features)
2. diabetes - GradientBoosting regressor (diabetes progression dataset, 8 features)

Run:  python train.py
"""
from pathlib import Path

import joblib
import numpy as np
from sklearn.datasets import load_breast_cancer, load_diabetes
from sklearn.ensemble import GradientBoostingRegressor, RandomForestClassifier
from sklearn.metrics import accuracy_score, mean_absolute_error, r2_score, roc_auc_score
from sklearn.model_selection import train_test_split

MODEL_DIR = Path(__file__).parent / "models"
MODEL_DIR.mkdir(exist_ok=True)

TUMOR_FEATURES = [
    "mean radius", "mean texture", "mean perimeter", "mean area",
    "mean smoothness", "mean compactness", "mean concavity", "mean concave points",
]
DIABETES_FEATURES = ["age", "sex", "bmi", "bp", "s1", "s2", "s3", "s6"]


def train_tumor():
    data = load_breast_cancer()
    idx = [list(data.feature_names).index(f) for f in TUMOR_FEATURES]
    X, y = data.data[:, idx], data.target  # target: 0 = malignant, 1 = benign
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    model = RandomForestClassifier(n_estimators=300, random_state=42, min_samples_leaf=2)
    model.fit(Xtr, ytr)
    proba = model.predict_proba(Xte)[:, 1]
    metrics = {
        "accuracy": round(float(accuracy_score(yte, model.predict(Xte))), 4),
        "roc_auc": round(float(roc_auc_score(yte, proba)), 4),
        "train_rows": int(len(Xtr)),
        "test_rows": int(len(Xte)),
        "importances": {f: round(float(i), 4) for f, i in zip(TUMOR_FEATURES, model.feature_importances_)},
        "dataset": "Wisconsin Diagnostic Breast Cancer (scikit-learn)",
        "algorithm": "Random Forest (300 trees)",
    }
    joblib.dump({"model": model, "features": TUMOR_FEATURES, "metrics": metrics,
                 "means": X.mean(axis=0).tolist()}, MODEL_DIR / "tumor.joblib")
    return metrics


def train_diabetes():
    data = load_diabetes(scaled=False)  # raw, human-readable units
    idx = [list(data.feature_names).index(f) for f in DIABETES_FEATURES]
    X, y = data.data[:, idx], data.target
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42)
    model = GradientBoostingRegressor(n_estimators=200, max_depth=2, learning_rate=0.05,
                                      subsample=0.8, random_state=42)
    model.fit(Xtr, ytr)
    pred = model.predict(Xte)
    metrics = {
        "r2": round(float(r2_score(yte, pred)), 4),
        "mae": round(float(mean_absolute_error(yte, pred)), 2),
        "train_rows": int(len(Xtr)),
        "test_rows": int(len(Xte)),
        "importances": {f: round(float(i), 4) for f, i in zip(DIABETES_FEATURES, model.feature_importances_)},
        "dataset": "Diabetes progression (scikit-learn)",
        "algorithm": "Gradient Boosting Regressor",
    }
    joblib.dump({"model": model, "features": DIABETES_FEATURES, "metrics": metrics,
                 "quartiles": np.percentile(y, [25, 50, 75]).tolist()}, MODEL_DIR / "diabetes.joblib")
    return metrics


if __name__ == "__main__":
    print("tumor   :", train_tumor())
    print("diabetes:", train_diabetes())
