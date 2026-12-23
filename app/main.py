import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.config import settings
from app.db import get_engine, migrate
from app.models import Recipe

log = logging.getLogger("uvicorn.error")
templates = Jinja2Templates(Path(__file__).parent / "templates")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Without DATABASE_URL the app still starts and says so, which makes the first setup easier.
    # If a migration fails, starting fails too, and FastAPI Cloud keeps the previous version running.
    if settings.database_url:
        migrate()
        log.info("Database is up to date")
    else:
        log.warning("DATABASE_URL is not set, running without a database")
    yield


app = FastAPI(title="Ochutnáno", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def count_recipes() -> int | None:
    """Number of recipes, or None if the database is missing or not answering."""
    if not settings.database_url:
        return None
    try:
        with Session(get_engine()) as session:
            return session.exec(select(func.count()).select_from(Recipe)).one()
    except SQLAlchemyError:
        log.exception("Database is not answering")
        return None


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        request,
        "home.html",
        {"recipes": count_recipes(), "configured": bool(settings.database_url)},
    )


@app.get("/health")
def health():
    ok = count_recipes() is not None
    return JSONResponse(
        {"app": "ok", "database": "ok" if ok else "unavailable"}, status_code=200 if ok else 503
    )


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return "User-agent: *\nDisallow: /\n"
