"""Cleaning, EDA, alerting, and export helpers."""
from io import BytesIO
from datetime import datetime
import pandas as pd
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def clean_dataset(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    steps: list[dict] = []
    before = len(frame)
    frame = frame.drop_duplicates().copy()
    steps.append({"step": "Duplicate removal", "detail": f"Removed {before - len(frame)} duplicate rows"})
    for col in frame.columns:
        missing = int(frame[col].isna().sum())
        if missing:
            if pd.api.types.is_numeric_dtype(frame[col]):
                frame[col] = frame[col].fillna(frame[col].median())
            else:
                frame[col] = frame[col].fillna("unknown")
            steps.append({"step": "Missing-value handling", "detail": f"Filled {missing} values in {col}"})
    if "amount" in frame:
        q1, q3 = frame.amount.quantile(.25), frame.amount.quantile(.75)
        iqr = q3 - q1
        outliers = int(((frame.amount < q1 - 1.5 * iqr) | (frame.amount > q3 + 1.5 * iqr)).sum()) if iqr else 0
        steps.append({"step": "Outlier detection", "detail": f"Detected {outliers} amount outliers using IQR"})
    steps.extend([
        {"step": "Categorical encoding", "detail": "Applied safely inside the model pipeline"},
        {"step": "Normalization & scaling", "detail": "Applied to numeric features inside the model pipeline"},
    ])
    return frame, steps


def eda(frame: pd.DataFrame) -> dict:
    numeric = frame.select_dtypes(include="number")
    def values(column: str) -> list[dict]:
        if column not in frame: return []
        return frame[column].fillna("unknown").astype(str).value_counts().head(12).rename_axis("label").reset_index(name="count").to_dict("records")
    return {
        "summary": numeric.describe().round(2).fillna(0).to_dict() if not numeric.empty else {},
        "correlation": numeric.corr().round(3).fillna(0).to_dict() if not numeric.empty else {},
        "fraud_distribution": values("is_fraud"), "transaction_types": values("transaction_type"),
        "locations": values("location"), "devices": values("device"), "merchants": values("merchant"),
        "generated_at": datetime.utcnow().isoformat(),
    }


def to_excel(frame: pd.DataFrame) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        frame.to_excel(writer, index=False, sheet_name="Transactions")
    return output.getvalue()


def to_pdf(frame: pd.DataFrame) -> bytes:
    output = BytesIO(); pdf = canvas.Canvas(output, pagesize=letter)
    text = pdf.beginText(36, 760); text.setFont("Helvetica", 9)
    for line in ["FraudShield Transaction Report", f"Generated: {datetime.utcnow().isoformat()}", ""] + frame.head(35).to_string(index=False).splitlines():
        text.textLine(line[:130])
    pdf.drawText(text); pdf.save()
    return output.getvalue()
