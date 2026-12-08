from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import structlog

from app.core.config import settings
from app.api.v1.router import api_router

logger = structlog.get_logger()

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Atlas Sonar API", lightweight_mode=settings.LIGHTWEIGHT_MODE)
    if settings.AUTO_INIT_DB:
        try:
            from app.database import Base, engine, SessionLocal
            import app.models  # noqa: F401 - ensure all SQLAlchemy models are registered
            from app.models.user import User, UserRole
            from app.core.auth import get_password_hash

            Base.metadata.create_all(bind=engine)
            db = SessionLocal()
            try:
                if db.query(User).count() == 0:
                    admin = User(
                        email=settings.DEFAULT_ADMIN_EMAIL,
                        username="admin",
                        hashed_password=get_password_hash(settings.DEFAULT_ADMIN_PASSWORD),
                        full_name="Responsable Conformité (Demo)",
                        role=UserRole.ADMIN.value,
                        organization="Atlas Sonar",
                        is_active=True,
                        is_superuser=True,
                    )
                    db.add(admin)
                    db.commit()
                    logger.info("Seeded default admin user", email=settings.DEFAULT_ADMIN_EMAIL)
            finally:
                db.close()
        except Exception as init_err:
            logger.warning("Auto DB init skipped or failed", error=str(init_err))

    # Start lightweight in-process monitoring scheduler when LIGHTWEIGHT_MODE=True
    from app.services.monitoring_scheduler import monitoring_scheduler
    monitoring_scheduler.start()
    try:
        yield
    finally:
        monitoring_scheduler.stop()
        logger.info("Shutting down Atlas Sonar API")

app = FastAPI(
    title="Atlas Sonar API",
    description="Professional Sanctions Screening Platform for Regulated Institutions",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Attestation-Reference", "X-Attestation-Hash", "Content-Disposition"],
)

app.include_router(api_router, prefix="/api/v1")

@app.get("/health")
async def health_check():
    from app.services.moroccan_entities import moroccan_entities_service
    return {
        "status": "healthy",
        "service": "Atlas Sonar",
        "version": "1.0.0",
        "mode": "lightweight" if settings.LIGHTWEIGHT_MODE else "full",
        "local_records_loaded": len(moroccan_entities_service.entities),
    }

@app.get("/")
async def root():
    return {
        "message": "Atlas Sonar API",
        "docs": "/docs",
        "health": "/health"
    }
