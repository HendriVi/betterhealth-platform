from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.auth import router as auth_router
from app.api.clinical import router as clinical_router
from app.api.routes import router
from app.brain_health.routes import router as brain_router
from app.core.config import get_settings
from app.core.middleware import SecurityMiddleware
from app.database.session import engine
from app.product.browser_auth import router as browser_router
from app.product.commerce import router as commerce_router
from app.product.routes import router as product_router
from app.research.routes import router as research_router
from app.schemas.outputs import ErrorOutput

app = FastAPI(
    responses={
        401: {"model": ErrorOutput},
        403: {"model": ErrorOutput},
        404: {"model": ErrorOutput},
        422: {"model": ErrorOutput},
    },
    title="BetterHealth Precision Metabolic Psychiatry API",
    version="0.1.0",
    description="Descriptive research backend. Synthetic development data. Clinical prediction and deployment require explicit activation gates.",
    openapi_url="/api/v1/openapi.json",
    docs_url="/docs",
)
app.add_middleware(SecurityMiddleware)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_settings().trusted_hosts)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(router, prefix="/api/v1")
app.include_router(clinical_router, prefix="/api/v1")
app.include_router(research_router, prefix="/api/v1")
app.include_router(brain_router, prefix="/api/v1")
app.include_router(product_router, prefix="/api/v1")
app.include_router(browser_router, prefix="/api/v1")
app.include_router(commerce_router, prefix="/api/v1")


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return JSONResponse(
        {"error": {"code": str(exc.status_code), "message": exc.detail}},
        status_code=exc.status_code,
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo raw inputs, credentials, psychiatric responses or values in errors/logs.
    return JSONResponse(
        {
            "error": {
                "code": "validation",
                "message": "Invalid request",
                "fields": [{"location": list(e["loc"]), "type": e["type"]} for e in exc.errors()],
            }
        },
        status_code=422,
    )


@app.exception_handler(ValueError)
async def value_error(request, exc):
    return JSONResponse({"error": {"code": "invalid_data", "message": str(exc)}}, status_code=422)


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    return JSONResponse(
        {
            "error": {
                "code": "conflict",
                "message": "Record conflicts with an existing record or database constraint",
            }
        },
        status_code=409,
    )


@app.get("/health/live", tags=["health"])
def live():
    return {"status": "alive"}


@app.get("/health/ready", tags=["health"])
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM alembic_version"))
    except Exception:
        raise HTTPException(503, "Database or migrations unavailable") from None
    return {"status": "ready", "clinical_activation": get_settings().clinical_activation}


# One origin for browser UI and API. No research files or patient records are static assets.


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (frontend_dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="frontend-assets")


@app.get("/manifest.webmanifest", include_in_schema=False)
def webmanifest():
    path = frontend_dist / "manifest.webmanifest"
    if not path.is_file():
        raise HTTPException(404, "Build frontend assets first")
    return FileResponse(path, media_type="application/manifest+json")


@app.get("/{ui_path:path}", include_in_schema=False)
def frontend(ui_path: str):
    if ui_path and ui_path.split("/")[0] not in {"login", "client", "clinician", "invitation"}:
        raise HTTPException(404, "Not found")
    path = frontend_dist / "index.html"
    if not path.is_file():
        raise HTTPException(
            503, "Frontend assets are not built; run npm ci and npm run build in frontend"
        )
    return FileResponse(path, media_type="text/html")
