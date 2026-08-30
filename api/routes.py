from datetime import datetime, timedelta
from io import StringIO
import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session
from api.schemas import PredictionResponse, RegisterRequest, TokenResponse, TransactionInput
from database.entities import Alert, AuditLog, FraudReport, Prediction, RiskScore, Transaction, User
from database.session import get_db
from services.analytics import clean_dataset, eda, to_excel, to_pdf
from services.ml import FEATURES, predict, train
from services.security import admin_user, create_token, current_user, hash_password, verify_password

router = APIRouter(prefix="/api/v1")

@router.post("/auth/register", response_model=TokenResponse)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter_by(email=body.email.lower()).first(): raise HTTPException(409, "Email already registered")
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password), role="admin" if db.query(User).count() == 0 else "analyst")
    db.add(user); db.commit(); db.refresh(user)
    return TokenResponse(access_token=create_token(user))

@router.post("/auth/login", response_model=TokenResponse)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter_by(email=form.username.lower()).first()
    if not user or not verify_password(form.password, user.password_hash): raise HTTPException(401, "Incorrect email or password")
    return TokenResponse(access_token=create_token(user))

@router.post("/auth/forgot-password")
def forgot_password(email: str, db: Session = Depends(get_db)):
    # Never disclose account existence. A production email provider would deliver a one-time reset link.
    db.add(AuditLog(event="password_reset_requested", detail=email.lower())); db.commit()
    return {"message": "If the address is registered, password reset instructions have been requested."}

@router.get("/dashboard")
def dashboard(_: User = Depends(current_user), db: Session = Depends(get_db)):
    total = db.query(Transaction).count(); fraud = db.query(Transaction).filter(Transaction.is_fraud.is_(True)).count()
    revenue = db.query(func.coalesce(func.sum(Transaction.amount), 0)).scalar()
    by_day = db.query(func.date(Transaction.occurred_at), func.count(Transaction.id), func.sum(func.coalesce(Transaction.is_fraud, False))).group_by(func.date(Transaction.occurred_at)).order_by(func.date(Transaction.occurred_at)).all()
    return {"total_transactions": total, "fraud_transactions": fraud, "normal_transactions": total - fraud, "fraud_percentage": round(fraud / total * 100, 2) if total else 0, "total_revenue": round(revenue, 2), "risk_score": round((fraud / total * 100) if total else 0, 2), "trend": [{"date": str(day), "transactions": count, "fraud": int(f or 0)} for day, count, f in by_day]}

@router.get("/transactions")
def list_transactions(limit: int = 100, _: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": t.id, "amount": t.amount, "type": t.transaction_type, "location": t.location, "device": t.device, "merchant": t.merchant, "occurred_at": t.occurred_at, "is_fraud": t.is_fraud, "probability": t.fraud_probability, "risk": t.risk_level} for t in db.query(Transaction).order_by(Transaction.occurred_at.desc()).limit(min(limit, 1000))]

@router.post("/transactions")
def create_transaction(body: TransactionInput, _: User = Depends(current_user), db: Session = Depends(get_db)):
    item = Transaction(**body.model_dump(exclude={"occurred_at"}), occurred_at=body.occurred_at or datetime.utcnow())
    probability, _ = predict(body.model_dump())
    item.fraud_probability = probability
    item.risk_level = "High" if probability >= .7 else "Medium" if probability >= .4 else "Low"
    db.add(item); db.commit(); db.refresh(item)
    if probability >= .7:
        db.add(Alert(severity="High", message=f"Risk score {probability:.0%} exceeds threshold", transaction_id=item.id))
        db.add(RiskScore(transaction_id=item.id, score=probability, level=item.risk_level, reason="Model fraud probability")); db.commit()
    average_amount = db.query(func.avg(Transaction.amount)).scalar() or item.amount
    recent_device_count = db.query(Transaction).filter(Transaction.device == item.device, Transaction.occurred_at >= datetime.utcnow() - timedelta(hours=1)).count()
    alert_rules = [
        (item.amount > average_amount * 3, "High", "Abnormal transaction amount"),
        (recent_device_count >= 4, "High", "Multiple transactions from one device in one hour"),
        (item.location.lower() in {"unknown", "unusual"}, "Medium", "Unusual location"),
        (item.device.lower() in {"unknown", "new"}, "Medium", "Suspicious device"),
    ]
    for triggered, severity, message in alert_rules:
        if triggered: db.add(Alert(severity=severity, message=message, transaction_id=item.id))
    db.commit()
    return {"id": item.id, "fraud_probability": probability, "risk_level": item.risk_level}

@router.delete("/transactions/{transaction_id}")
def delete_transaction(transaction_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.get(Transaction, transaction_id)
    if not item: raise HTTPException(404, "Transaction not found")
    db.delete(item); db.commit(); return {"deleted": transaction_id}

@router.post("/transactions/upload")
async def upload_transactions(file: UploadFile = File(...), _: User = Depends(current_user), db: Session = Depends(get_db)):
    if not file.filename or not file.filename.lower().endswith(".csv"): raise HTTPException(400, "Upload a CSV file")
    frame = pd.read_csv(StringIO((await file.read()).decode("utf-8-sig")))
    missing = set(FEATURES) - set(frame.columns)
    if missing: raise HTTPException(400, f"Missing required columns: {', '.join(sorted(missing))}")
    for _, row in frame.iterrows():
        db.add(Transaction(**{k: (None if pd.isna(row.get(k)) else row.get(k)) for k in FEATURES}, is_fraud=None if pd.isna(row.get("is_fraud")) else bool(row.get("is_fraud"))))
    db.commit(); return {"uploaded": len(frame), "columns": list(frame.columns)}

@router.get("/transactions/export/{format}")
def export_transactions(format: str, _: User = Depends(current_user), db: Session = Depends(get_db)):
    frame = pd.DataFrame([{"id": t.id, "amount": t.amount, "transaction_type": t.transaction_type, "location": t.location, "device": t.device, "merchant": t.merchant, "occurred_at": t.occurred_at, "is_fraud": t.is_fraud, "fraud_probability": t.fraud_probability, "risk_level": t.risk_level} for t in db.query(Transaction).all()])
    if format == "csv": return Response(frame.to_csv(index=False), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=transactions.csv"})
    if format == "excel": return Response(to_excel(frame), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=transactions.xlsx"})
    if format == "pdf": return Response(to_pdf(frame), media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=transactions.pdf"})
    raise HTTPException(400, "format must be csv, excel, or pdf")

@router.get("/analytics/eda")
def exploratory_analysis(_: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Transaction).all()
    return eda(pd.DataFrame([{f: getattr(r, f) for f in FEATURES} | {"is_fraud": r.is_fraud, "occurred_at": r.occurred_at} for r in rows]))

@router.post("/analytics/clean")
def cleaning_preview(_: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Transaction).all()
    frame, steps = clean_dataset(pd.DataFrame([{f: getattr(r, f) for f in FEATURES} | {"is_fraud": r.is_fraud} for r in rows]))
    return {"rows_before": len(rows), "rows_after": len(frame), "steps": steps}

@router.get("/analytics/report/{period}")
def report(period: str, _: User = Depends(current_user), db: Session = Depends(get_db)):
    if period not in {"daily", "weekly", "monthly"}: raise HTTPException(400, "period must be daily, weekly, or monthly")
    since = datetime.utcnow() - timedelta(days={"daily": 1, "weekly": 7, "monthly": 30}[period])
    rows = db.query(Transaction).filter(Transaction.occurred_at >= since).all()
    fraud = [x for x in rows if x.is_fraud]
    locations = pd.Series([x.location for x in fraud]).value_counts().head(5).to_dict() if fraud else {}
    summary = {"period": period, "transactions": len(rows), "fraud_transactions": len(fraud), "loss_estimation": round(sum(x.amount for x in fraud), 2), "top_risk_locations": locations, "high_risk_customers": [], "fraud_categories": pd.Series([x.transaction_type for x in fraud]).value_counts().to_dict() if fraud else {}}
    db.add(FraudReport(period=period, summary=str(summary), loss_estimate=summary["loss_estimation"])); db.commit()
    return summary

@router.get("/alerts")
def alerts(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": a.id, "severity": a.severity, "message": a.message, "acknowledged": a.acknowledged, "created_at": a.created_at} for a in db.query(Alert).order_by(Alert.created_at.desc()).limit(100)]

@router.get("/admin/users")
def users(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [{"id": u.id, "email": u.email, "name": u.full_name, "role": u.role, "active": u.is_active, "created_at": u.created_at} for u in db.query(User).all()]

@router.get("/admin/logs")
def logs(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [{"event": l.event, "detail": l.detail, "created_at": l.created_at} for l in db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(100)]

@router.patch("/admin/users/{user_id}")
def update_user(user_id: int, is_active: bool | None = None, role: str | None = None, _: User = Depends(admin_user), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user: raise HTTPException(404, "User not found")
    if is_active is not None: user.is_active = is_active
    if role is not None:
        if role not in {"admin", "analyst"}: raise HTTPException(400, "role must be admin or analyst")
        user.role = role
    db.add(AuditLog(event="user_updated", detail=f"user_id={user_id}")); db.commit()
    return {"id": user.id, "role": user.role, "active": user.is_active}

@router.post("/models/train")
def train_model(_: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Transaction).all()
    result = train(pd.DataFrame([{f: getattr(x, f) for f in FEATURES} | {"is_fraud": x.is_fraud} for x in rows]))
    return result

@router.post("/predict", response_model=PredictionResponse)
def prediction(body: TransactionInput, _: User = Depends(current_user), db: Session = Depends(get_db)):
    probability, model_name = predict(body.model_dump())
    level = "Critical" if probability >= .85 else "High" if probability >= .70 else "Medium" if probability >= .40 else "Low"
    action = "Block and investigate immediately" if probability >= .70 else "Send for manual review" if probability >= .40 else "Approve with monitoring"
    db.add(Prediction(probability=probability, label=probability >= .5, model_name=model_name)); db.commit()
    return PredictionResponse(fraud=probability >= .5, fraud_probability=round(probability, 4), confidence_score=round(max(probability, 1-probability), 4), risk_level=level, suggested_action=action, model_name=model_name)
