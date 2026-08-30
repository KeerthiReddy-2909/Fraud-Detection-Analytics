from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.routes import router
from backend.config import get_settings
from database.entities import Base
from database.session import engine

cfg = get_settings()
app = FastAPI(title=cfg.app_name, version="1.0.0", description="Secure fraud analytics and model scoring API")
app.add_middleware(CORSMiddleware, allow_origins=cfg.cors_origins.split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(router)

@app.on_event("startup")
def initialize_database(): Base.metadata.create_all(bind=engine)

@app.get("/health")
def health(): return {"status": "healthy", "service": cfg.app_name}
