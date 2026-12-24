import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api import auth, chat, classification, comparison, dashboard, documents, extraction, reports, search, summarization, system, translation
from app.config import settings
from app.database import init_db
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_logging import RequestLoggingMiddleware

logging.basicConfig(level=logging.DEBUG if settings.debug else logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("nexalingo")


@asynccontextmanager
async def lifespan(_: FastAPI):
    for d in (settings.upload_dir, settings.vector_dir, settings.report_dir):
        d.mkdir(parents=True, exist_ok=True)
    if settings.should_auto_create:
        init_db()
    if settings.environment == "production" and settings.secret_key.startswith("dev-only"):
        raise RuntimeError("SECRET_KEY must be set to a strong random value in production.")
    yield


app = FastAPI(
    title="NexaLingo API",
    version=__version__,
    description="AI-powered document intelligence: OCR, summarisation, RAG chat, semantic search, extraction, comparison and reports.",
    lifespan=lifespan,
)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition", "X-Request-ID"],
)


@app.exception_handler(StarletteHTTPException)
async def http_exc_handler(_: Request, exc: StarletteHTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    errs = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]} for e in exc.errors()]
    first = errs[0]["message"] if errs else "Invalid request."
    return JSONResponse({"detail": first, "errors": errs}, status_code=422)


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "An internal error occurred. Please try again."}, status_code=500)


for r in (auth, documents, summarization, chat, extraction, classification, search, comparison, translation, reports, dashboard, system):
    app.include_router(r.router)


@app.get("/api/health", tags=["System"])
def health():
    return {"status": "ok", "version": __version__}
