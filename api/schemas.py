from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TransactionInput(BaseModel):
    external_id: str | None = None
    amount: float = Field(gt=0, le=10_000_000)
    transaction_type: str = "card"
    location: str = "unknown"
    device: str = "unknown"
    customer_age: int = Field(default=30, ge=18, le=120)
    payment_method: str = "card"
    merchant: str = "unknown"
    occurred_at: datetime | None = None
    is_fraud: bool | None = None


class PredictionResponse(BaseModel):
    fraud: bool
    fraud_probability: float
    confidence_score: float
    risk_level: str
    suggested_action: str
    model_name: str
