import logging

from fastapi import FastAPI

from app.config import get_settings
from app.database import engine, Base
from app.routers import webhooks, clients

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

settings = get_settings()

# Create FastAPI app
app = FastAPI(
    title="Missed Call AI",
    description="AI-powered missed call recovery and booking automation system",
    version="1.0.0",
)

# Include routers
app.include_router(webhooks.router)
app.include_router(clients.router)


@app.on_event("startup")
def on_startup():
    """Create database tables on startup (dev convenience)."""
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables created")
    logger.info(f"App running | Debug: {settings.debug}")


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "missed-call-ai"}
