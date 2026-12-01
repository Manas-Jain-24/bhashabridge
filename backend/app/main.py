import sys
import os
import logging
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse
from app.core.config import settings
from app.core.http import ApiMiddleware, api_error
from app.models.database import init_db, check_db_health
from app.services.transliteration.service import transliteration_service
from app.services.translation.indictrans2 import indictrans2_adapter
from app.services.explanation.llm_tutor import llm_tutor
from app.core.auth import current_user, Identity
from app.services.runtime import provider_status, metrics, start_inference, stop_inference

logger = logging.getLogger("bhashabridge")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Safe startup: initialize tables and default seeds if needed
    skip_init = (
        getattr(app.state, "skip_init_db", False)
        or getattr(settings, "TESTING", False)
        or not getattr(settings, "INIT_DB_ON_STARTUP", True)
        or os.getenv("TESTING", "").lower() in ("true", "1")
        or "pytest" in sys.modules
        or os.getenv("PYTEST_CURRENT_TEST") is not None
    )
    if skip_init:
        logger.info("[*] Database startup initialization skipped (test/custom mode).")
    else:
        try:
            target_engine = getattr(app.state, "db_engine", None)
            init_db(target_engine=target_engine)
            logger.info("[*] BhashaBridge database initialization completed.")
        except Exception as exc:
            logger.error("Database startup initialization error (%s)", type(exc).__name__)
            raise
    if settings.APP_ENV == "production":
        start_inference()
    yield
    if settings.APP_ENV == "production":
        stop_inference()
    logger.info("[*] BhashaBridge application shutdown complete.")

documentation_options = {"openapi_url": None} if settings.APP_ENV == "production" else {}
app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.PROJECT_VERSION,
    description="NLP-powered Hindi–Marathi language-learning backend with Roman-Devanagari bridge.",
    lifespan=lifespan,
    **documentation_options,
)

# CORS configuration: Wildcard '*' disables credentials to avoid browser rejection
has_wildcard_cors = any(origin == "*" for origin in settings.CORS_ORIGINS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=not has_wildcard_cors,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"] if settings.APP_ENV == "production" else ["*"],
    allow_headers=["Content-Type", "X-CSRF-Token"] if settings.APP_ENV == "production" else ["*"],
)
app.add_middleware(ApiMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, _exc: RequestValidationError):
    return api_error(422, "invalid_request", "Check the submitted fields and retry.", request.state.request_id)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    code = {400: "invalid_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found",
            409: "conflict", 422: "invalid_request", 429: "rate_limited", 503: "unavailable", 504: "timeout"}
    return api_error(exc.status_code, code.get(exc.status_code, "request_failed"),
                     exc.detail, request.state.request_id, exc.headers)

from app.api.routes import analyze, translate, transliterate, explain, practice, progress, gamification, auth, corrections

app.include_router(analyze.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Analysis & Learning"])
app.include_router(translate.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Translation"])
app.include_router(transliterate.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Transliteration"])
app.include_router(explain.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Explanations"])
app.include_router(practice.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Practice Engine"])
app.include_router(progress.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Learner Progress"])
app.include_router(gamification.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Gamification Hub"])
app.include_router(auth.router, prefix='/api', tags=['Accounts'])
app.include_router(corrections.router, prefix='/api', tags=['Corrections'])

@app.get("/api/health")
def health_check():
    target_engine = getattr(app.state, "db_engine", None)
    db_status = check_db_health(target_engine=target_engine)
    return {
        "status": "healthy" if db_status["status"] == "connected" else "degraded",
        "service": settings.PROJECT_NAME,
        "version": settings.PROJECT_VERSION,
        "provider": {"configured":bool(llm_tutor.is_available), **provider_status()},
        "database": {"status": db_status["status"], "type": db_status["type"]},
        "models": model_health(),
    }


@app.get("/api/health/models")
def model_health():
    from app.services.translation.neural_transformer import neural_transformer_translator

    translit_neural = getattr(transliteration_service, "_is_loaded", False)
    trans_neural = getattr(indictrans2_adapter, "is_loaded", False)
    if settings.TRANSLATION_ENGINE == "m2m100" and neural_transformer_translator._is_loaded:
        translation_status = "m2m100_neural"
    elif settings.TRANSLATION_ENGINE == "m2m100" and not neural_transformer_translator._load_failed:
        translation_status = "m2m100_not_loaded"
    elif settings.TRANSLATION_ENGINE == "indictrans2" and trans_neural:
        translation_status = "indictrans2_neural"
    elif settings.TRANSLATION_ENGINE == "indictrans2" and not getattr(indictrans2_adapter, "_load_failed", False):
        translation_status = "indictrans2_not_loaded"
    else:
        translation_status = "curated_modular_fallback"
    return {
        "transliteration": "neural_seq2seq" if translit_neural else "rule_fallback",
        "translation": translation_status,
        "indictrans2": "loaded" if trans_neural else "unavailable" if indictrans2_adapter._load_failed else "not_loaded",
        "explanation_tutor": "gemini_sensei" if llm_tutor.is_available and settings.TRANSLATION_MODE == "hybrid" else "local_ud_rules",
    }


@app.get("/api/languages")
def supported_languages():
    from app.core.languages import LANGUAGES
    return LANGUAGES


@app.get("/api/health/live")
def liveness():
    return {"status": "alive"}


@app.get("/api/health/ready")
def readiness(response: Response):
    from app.models.database import engine
    from app.models.migrations import is_current

    target_engine = getattr(app.state, "db_engine", None) or engine
    try:
        with target_engine.connect() as connection:
            ready = is_current(connection)
    except Exception:
        ready = False
    response.status_code = 200 if ready else 503
    return {"status": "ready" if ready else "unavailable"}


from app.api.routes import arcade
app.include_router(arcade.router, dependencies=[Depends(current_user)], prefix="/api", tags=["Multilingual Arcade"])


@app.get('/api/operations/metrics')
def runtime_metrics(user: Identity = Depends(current_user)):
    if user.role not in ('local', 'reviewer'):
        raise HTTPException(403, 'Operations access is required')
    from app.models.database import engine
    pool = (getattr(app.state, "db_engine", None) or engine).pool
    result = metrics()
    result["database"] = {"status": check_db_health(getattr(app.state, "db_engine", None))["status"]}
    if hasattr(pool, "checkedout"):
        result["database"]["pool"] = {"size": pool.size(), "checked_out": pool.checkedout()}
    return result


# A single-origin deployment can serve the built React app directly, keeping
# browser API calls and secure session cookies on the same host.
_frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_frontend_index = _frontend_dist / "index.html"


@app.get("/{requested_path:path}", include_in_schema=False)
def frontend_app(requested_path: str):
    if not _frontend_index.is_file() or requested_path == "api" or requested_path.startswith("api/"):
        raise HTTPException(404, "Not found")
    requested_file = (_frontend_dist / requested_path).resolve()
    if _frontend_dist.resolve() not in requested_file.parents and requested_file != _frontend_dist.resolve():
        raise HTTPException(404, "Not found")
    if requested_file.is_file():
        return FileResponse(requested_file)
    return FileResponse(_frontend_index)
