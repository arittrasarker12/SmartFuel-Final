import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend.app.core.config import PROJECT_ROOT, settings
from backend.app.database import SessionLocal, init_db
from backend.app.routers import (
    admin,
    ai,
    auth,
    delivery,
    inventory,
    legacy,
    orders,
    sales,
    stations,
    users,
)
from backend.app.services.settings_helper import ensure_default_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.environ.get("SMARTFUEL_SKIP_LIFESPAN_INIT") != "1":
        init_db()
        db = SessionLocal()
        try:
            ensure_default_settings(db)
        finally:
            db.close()
    yield


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.PROJECT_NAME,
        description=(
            "AI-Based SmartFuel - Intelligent Fuel Availability and Demand Prediction Platform "
            "(Member 1 Backend API)"
        ),
        version=settings.VERSION,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Core RESTful Routers
    application.include_router(auth.router)
    application.include_router(users.router)
    application.include_router(stations.router)
    application.include_router(inventory.router)
    application.include_router(sales.router)
    application.include_router(orders.router)
    application.include_router(delivery.router)
    application.include_router(admin.router)
    application.include_router(ai.router)

    # Backward-compatibility aliases for existing React/static frontend
    application.include_router(legacy.router)

    static_dir = PROJECT_ROOT / "static"
    templates_dir = PROJECT_ROOT / "templates"
    if static_dir.is_dir():
        application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @application.get("/api/health", tags=["Health"])
    def health_check():
        return {"success": True, "status": "ok", "version": settings.VERSION}

    @application.get("/", response_class=HTMLResponse, include_in_schema=False)
    def serve_index():
        index_path = templates_dir / "index.html"
        if index_path.is_file():
            return HTMLResponse(content=index_path.read_text(encoding="utf-8"))
        return HTMLResponse(
            content="<h1>AI-Based SmartFuel API</h1><p>Visit <a href='/docs'>/docs</a> for API documentation.</p>"
        )

    return application


app = create_app()
