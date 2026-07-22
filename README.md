# FraudShield Analytics

FraudShield is a secure starter platform for ingesting financial transactions, monitoring fraud trends, training a classification model, and scoring transactions through a FastAPI REST API and Streamlit dashboard.

## What is included

- JWT login/registration, bcrypt password hashing, and first-user admin bootstrap.
- SQLite by default (switchable to MySQL via `DATABASE_URL`), SQLAlchemy entities for users, transactions, predictions, and audit logs.
- CSV ingestion, preview/search/filter/delete, CSV/Excel/PDF export, data cleaning audit, EDA, dashboard KPIs, trends, reports, alerts, and admin views.
- Logistic Regression, Decision Tree, Random Forest, and Gradient Boosting comparison with SMOTE; metrics, ROC curve, confusion matrix, and automatic best-model selection. Isolation Forest is retained as the unsupervised anomaly-analysis extension point.
- Docker Compose setup and a smoke test.

## Run locally

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn backend.main:app --reload
# In a second terminal
streamlit run frontend/app.py
```

Open `http://localhost:8501`, register the first account, then upload a CSV. API docs are available at `http://localhost:8000/docs`.

## CSV schema

Required columns: `amount`, `transaction_type`, `location`, `device`, `customer_age`, `payment_method`, `merchant`.

Optional: `is_fraud` (0/1 or false/true). Include this field to train the model.

## Docker

```powershell
docker compose up --build
```

## Architecture

`frontend/` is the Streamlit client; `api/` owns HTTP routes and schemas; `services/` owns security and ML orchestration; `database/` owns persistence. The API is versioned under `/api/v1`; protected endpoints require a Bearer JWT.

## User guide

1. Register the first user (it receives the `admin` role).
2. Upload a CSV in **Data upload**; inspect quality operations and EDA in **Data cleaning & EDA**.
3. Ensure `is_fraud` has both 0 and 1 values, then train models in **Model training**.
4. Use **Predict fraud** for real-time scoring and **Reports & alerts** for scheduled-period summaries and export files.

## API groups

- `/auth`: registration, JWT login, forgot-password request.
- `/dashboard`, `/transactions`, `/predict`: operational analysis and scoring.
- `/analytics`, `/models`, `/alerts`: EDA, cleaning, reports, training, and alert feeds.
- `/admin`: administrator-only users and audit logs.

The live OpenAPI reference is served at `/docs`.

## Deployment

For Render or Railway, set the API start command to `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT`; deploy the Streamlit service separately with `python -m streamlit run frontend/app.py --server.port $PORT`. Set `DATABASE_URL`, `SECRET_KEY`, and `CORS_ORIGINS` as protected environment variables. Use `database/schema.sql` when provisioning MySQL.

## Production notes

Set a long random `SECRET_KEY`, use a managed MySQL connection string, restrict `CORS_ORIGINS`, add database migrations (Alembic), move uploaded datasets to object storage, and run behind HTTPS. Do not use the included development secret in a deployment.
