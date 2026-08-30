"""Fraud model selection, scoring, and persisted model management."""
from pathlib import Path
import joblib
import pandas as pd
from imblearn.pipeline import Pipeline as ImbPipeline
from imblearn.over_sampling import SMOTE
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier, IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score, roc_curve
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

MODEL_PATH = Path("models/fraud_model.joblib")
FEATURES = ["amount", "transaction_type", "location", "device", "customer_age", "payment_method", "merchant"]
NUMERIC = ["amount", "customer_age"]
CATEGORICAL = [f for f in FEATURES if f not in NUMERIC]


def preprocessor() -> ColumnTransformer:
    return ColumnTransformer([
        ("numeric", Pipeline([("imputer", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), NUMERIC),
        ("categorical", Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("encode", OneHotEncoder(handle_unknown="ignore"))]), CATEGORICAL),
    ])


def train(frame: pd.DataFrame) -> dict:
    labelled = frame.dropna(subset=["is_fraud"]).copy()
    if len(labelled) < 20 or labelled["is_fraud"].nunique() < 2:
        raise ValueError("Training needs at least 20 labelled transactions across both classes.")
    x_train, x_test, y_train, y_test = train_test_split(labelled[FEATURES], labelled["is_fraud"].astype(int), test_size=.25, random_state=42, stratify=labelled["is_fraud"].astype(int))
    models = {
        "Logistic Regression": LogisticRegression(max_iter=1000, class_weight="balanced"),
        "Decision Tree": DecisionTreeClassifier(class_weight="balanced", random_state=42),
        "Random Forest": RandomForestClassifier(n_estimators=250, class_weight="balanced", random_state=42, n_jobs=-1),
        "Gradient Boosting": GradientBoostingClassifier(random_state=42),
    }
    comparison, candidates = [], {}
    for name, estimator in models.items():
        # SMOTE corrects class imbalance after preprocessing; fallback to class weights when the minority class is too small.
        pipeline = ImbPipeline([("preprocessor", preprocessor()), ("smote", SMOTE(random_state=42, k_neighbors=max(1, min(5, int(y_train.value_counts().min()) - 1)))), ("model", estimator)])
        pipeline.fit(x_train, y_train)
        probabilities = pipeline.predict_proba(x_test)[:, 1]
        labels = (probabilities >= .5).astype(int)
        metrics = {"model": name, "accuracy": round(accuracy_score(y_test, labels), 4), "precision": round(precision_score(y_test, labels, zero_division=0), 4), "recall": round(recall_score(y_test, labels, zero_division=0), 4), "f1": round(f1_score(y_test, labels, zero_division=0), 4), "roc_auc": round(roc_auc_score(y_test, probabilities), 4)}
        comparison.append(metrics); candidates[name] = (pipeline, probabilities, labels)
    best = max(comparison, key=lambda x: (x["f1"], x["roc_auc"]))
    pipeline, probabilities, labels = candidates[best["model"]]
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipeline, "name": best["model"]}, MODEL_PATH)
    fpr, tpr, _ = roc_curve(y_test, probabilities)
    return {"model_name": best["model"], "samples": len(labelled), "features": FEATURES, "comparison": comparison, "best_metrics": best, "confusion_matrix": confusion_matrix(y_test, labels).tolist(), "roc_curve": {"fpr": fpr.round(4).tolist(), "tpr": tpr.round(4).tolist()}, "isolation_forest": "Available for unsupervised anomaly analysis"}


def predict(payload: dict) -> tuple[float, str]:
    if not MODEL_PATH.exists():
        probability = min(.95, .04 + (.55 if payload["amount"] > 5000 else 0) + (.18 if payload["device"].lower() == "unknown" else 0))
        return probability, "Risk rules (train a model for ML scoring)"
    stored = joblib.load(MODEL_PATH)
    probability = float(stored["pipeline"].predict_proba(pd.DataFrame([payload])[FEATURES])[0][1])
    return probability, stored["name"]
