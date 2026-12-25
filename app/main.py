import datetime as dt
import hashlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Route

from app import agents, auth, backup, forms, photos, recipes
from app.auth import Role
from app.config import settings
from app.db import get_engine, migrate
from app.models import Recipe

HERE = Path(__file__).parent
log = logging.getLogger("uvicorn.error")

templates = Jinja2Templates(HERE / "templates")
# Changes with the file, so browsers and the CDN never show an old design after a deploy.
templates.env.globals["css_version"] = hashlib.sha256(
    (HERE / "static" / "style.css").read_bytes()
).hexdigest()[:10]
templates.env.filters["datum"] = lambda d: f"{d.day}. {d.month}. {d.year}"
templates.env.filters["cas"] = lambda minutes: " ".join(
    part
    for part, shown in (
        (f"{minutes // 60} h", minutes >= 60),
        (f"{minutes % 60} min", minutes % 60),
    )
    if shown
)
templates.env.filters["domena"] = lambda url: (urlsplit(url).hostname or "").removeprefix("www.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Without DATABASE_URL the app still starts, and /health reports the problem.
    # If a migration fails, starting fails too, and FastAPI Cloud keeps the previous version running.
    if settings.database_url:
        migrate()
        log.info("Database is up to date")
    else:
        log.warning("DATABASE_URL is not set, running without a database")
    if not auth.is_configured():
        log.warning("APP_PASSWORD or SESSION_SECRET is not set, nobody can log in")
    if settings.friend_password and settings.friend_password == settings.app_password:
        log.warning("FRIEND_PASSWORD is the same as APP_PASSWORD, friend login is off")
    if settings.good_friend_password in (settings.app_password, settings.friend_password) and (
        settings.good_friend_password
    ):
        log.warning("GOOD_FRIEND_PASSWORD is the same as another one, good friend login is off")
    if not settings.api_key:
        log.warning("API_KEY is not set, agents have no access")
    app.state.mcp = agents.create_mcp_app()
    async with app.state.mcp.router.lifespan_context(app.state.mcp):
        yield


app = FastAPI(title="Ochutnáno", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
app.include_router(agents.api)
app.include_router(agents.upload)
app.router.routes.append(Route("/mcp", agents.McpEndpoint()))


CurrentRole = Annotated[Role, Depends(auth.require_login)]
Db = agents.Db


@app.middleware("http")
async def keep_private(request: Request, call_next):
    """Pages must not be stored by the CDN in front of the app, or shown inside other sites."""
    path = request.url.path
    uses_key = path.startswith("/api/") or path == "/mcp"
    if request.method == "POST" and not uses_key and not auth.is_same_origin(request):
        response = PlainTextResponse("Formulář musí přijít z této stránky.", 403)
    else:
        response = await call_next(request)
    if not request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "private, no-store")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


# --- Open to everyone ---


@app.exception_handler(auth.LoginRequired)
def ask_for_login(request: Request, exc: auth.LoginRequired):
    return RedirectResponse("/prihlaseni", status_code=303)


@app.exception_handler(StarletteHTTPException)
def show_error(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": exc.detail}, exc.status_code, exc.headers)
    messages = {403: "Tohle může jen majitel.", 404: "Tady nic není."}
    message = messages.get(exc.status_code, "Něco se nepovedlo.")
    return templates.TemplateResponse(
        request, "error.html", {"message": message}, status_code=exc.status_code
    )


@app.exception_handler(recipes.NotFound)
def not_found(request: Request, exc: recipes.NotFound):
    return JSONResponse({"error": str(exc)}, 404)


@app.exception_handler(recipes.Conflict)
def conflict(request: Request, exc: recipes.Conflict):
    return JSONResponse({"error": str(exc)}, 409)


@app.get("/prihlaseni", response_class=HTMLResponse)
def login_page(request: Request):
    if auth.read_token(request.cookies.get(auth.COOKIE, "")):
        return RedirectResponse("/", status_code=303)
    error = None if auth.is_configured() else "Přihlášení ještě není nastavené."
    return templates.TemplateResponse(request, "login.html", {"error": error})


@app.post("/prihlaseni", response_class=HTMLResponse)
def login(request: Request, password: Annotated[str, Form()] = ""):
    if auth.too_many_failures():
        error, status = "Příliš mnoho pokusů. Zkus to za 10 minut.", 429
    elif role := auth.check_password(password):
        response = RedirectResponse("/", status_code=303)
        auth.set_cookie(request, response, role)
        return response
    else:
        auth.record_failure()
        error, status = "Tohle heslo nesedí.", 401
    return templates.TemplateResponse(request, "login.html", {"error": error}, status_code=status)


@app.post("/odhlaseni")
def logout():
    response = RedirectResponse("/prihlaseni", status_code=303)
    response.delete_cookie(auth.COOKIE)
    return response


@app.get("/health")
def health():
    ok = False
    if settings.database_url:
        try:
            with Session(get_engine()) as session:
                session.execute(text("SELECT 1"))
            ok = True
        except SQLAlchemyError:
            log.exception("Database is not answering")
    return JSONResponse(
        {"app": "ok", "database": "ok" if ok else "unavailable"}, status_code=200 if ok else 503
    )


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return "User-agent: *\nDisallow: /\n"


# --- Only after login: put every page that shows recipes on this router ---

private = APIRouter(dependencies=[Depends(auth.require_login)])


@private.get("/", response_class=HTMLResponse)
def home(request: Request, role: CurrentRole, session: Db, hledat: str = "", stitek: str = ""):
    everything = recipes.list_recipes(session, role)
    found = recipes.list_recipes(session, role, hledat) if hledat.strip() else everything
    if stitek:
        found = [recipe for recipe in found if stitek in recipe.tags]
    context = {
        "role": role,
        "cards": recipes.cards(session, found),
        "tags": [tag for tag, _ in recipes.tag_counts(everything)],
        "total": len(everything),
        "query": hledat.strip(),
        "tag": stitek,
    }
    return templates.TemplateResponse(request, "home.html", context)


@private.get("/recept/{slug}", response_class=HTMLResponse)
def recipe_page(request: Request, slug: str, role: CurrentRole, session: Db):
    recipe = recipes.get_recipe(session, role, slug)
    if recipe is None:
        raise HTTPException(404)
    context = {
        "role": role,
        "recipe": recipe,
        "photo_id": recipes.photo_id(session, recipe),
        "cooked": recipes.cooked_dates(session, recipe),
        "today": recipes.today(),
    }
    return templates.TemplateResponse(request, "recipe.html", context)


@private.get("/foto/{photo_id}")
def photo(photo_id: int, role: CurrentRole, session: Db, nahled: bool = False):
    data = recipes.get_photo(session, role, photo_id, thumb=nahled)
    if data is None:
        raise HTTPException(404)
    # "private": the browser may keep it, the CDN may not.
    headers = {"Cache-Control": "private, max-age=31536000, immutable"}
    return Response(data, media_type="image/webp", headers=headers)


app.include_router(private)


# --- Only for the owner: put everything that changes something on this router ---

owner = APIRouter(prefix="/recept/{slug}", dependencies=[Depends(auth.require_owner)])


def the_recipe(
    slug: str, role: Annotated[Role, Depends(auth.require_owner)], session: Db
) -> Recipe:
    recipe = recipes.get_recipe(session, role, slug)
    if recipe is None:
        raise HTTPException(404)
    return recipe


TheRecipe = Annotated[Recipe, Depends(the_recipe)]


def back_to(recipe: Recipe, place: str = "") -> RedirectResponse:
    return RedirectResponse(f"/recept/{recipe.slug}{place}", status_code=303)


@owner.post("/ochutnano")
def cook(recipe: TheRecipe, session: Db):
    recipes.mark_cooked(session, recipe.slug)
    return back_to(recipe, "#prehled")


@owner.post("/ochutnano/zrusit")
def uncook(recipe: TheRecipe, session: Db, datum: Annotated[dt.date, Form()]):
    recipes.unmark_cooked(session, recipe, datum)
    return back_to(recipe, "#prehled")


@owner.post("/hodnoceni")
def rate(recipe: TheRecipe, session: Db, hodnoceni: Annotated[int, Form(ge=1, le=5)]):
    # Pressing the current rating again removes it.
    recipe.rating = None if recipe.rating == hodnoceni else hodnoceni
    session.commit()
    return back_to(recipe, "#prehled")


@owner.post("/poznamka")
def write_note(
    recipe: TheRecipe, session: Db, poznamka: Annotated[str, Form(max_length=10000)] = ""
):
    recipe.note = poznamka.replace("\r\n", "\n").strip() or None
    session.commit()
    return back_to(recipe, "#poznamka")


def edit_page(request: Request, recipe: Recipe, form: dict, errors: list[str]):
    context = {"role": Role.owner, "recipe": recipe, "form": form, "errors": errors}
    return templates.TemplateResponse(
        request, "edit.html", context, status_code=422 if errors else 200
    )


@owner.get("/upravit", response_class=HTMLResponse)
def show_edit(request: Request, recipe: TheRecipe):
    return edit_page(request, recipe, forms.from_recipe(recipe), [])


@owner.post("/upravit", response_class=HTMLResponse)
def save_edit(
    request: Request,
    recipe: TheRecipe,
    session: Db,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    tags: Annotated[str, Form()] = "",
    time_minutes: Annotated[str, Form()] = "",
    servings: Annotated[str, Form()] = "",
    ingredients: Annotated[str, Form()] = "",
    steps: Annotated[str, Form()] = "",
    source_url: Annotated[str, Form()] = "",
    private: Annotated[bool, Form()] = False,
    photo: Annotated[UploadFile | None, File()] = None,
):
    form = {
        "title": title,
        "description": description,
        "tags": tags,
        "time_minutes": time_minutes,
        "servings": servings,
        "ingredients": ingredients,
        "steps": steps,
        "source_url": source_url,
        "private": private,
    }
    data, errors = forms.to_recipe(form, recipe)
    if errors:
        return edit_page(request, recipe, form, errors)
    try:
        recipes.edit(session, recipe, data)
    except recipes.Conflict:
        return edit_page(
            request, recipe, form, ["Recept s tímhle odkazem na zdroj už ve sbírce je."]
        )
    if photo and photo.filename:
        try:
            content = photo.file.read(photos.MAX_BYTES + 1)
            if len(content) > photos.MAX_BYTES:
                raise photos.PhotoError("the file is larger than 15 MB")
            recipes.store_photo(session, recipe.id, content)
        except photos.PhotoError:
            message = "Text je uložený, ale fotku nejde použít. Zkus JPEG nebo PNG do 15 MB."
            return edit_page(request, recipe, form, [message])
    return back_to(recipe)


@owner.get("/smazat", response_class=HTMLResponse)
def confirm_delete(request: Request, recipe: TheRecipe, session: Db):
    context = {
        "role": Role.owner,
        "recipe": recipe,
        "times_cooked": len(recipes.cooked_dates(session, recipe)),
    }
    return templates.TemplateResponse(request, "delete.html", context)


@owner.post("/smazat")
def delete(recipe: TheRecipe, session: Db):
    recipes.delete(session, recipe)
    return RedirectResponse("/", status_code=303)


app.include_router(owner)


# --- Backup, also only for the owner ---

backups = APIRouter(prefix="/zaloha", dependencies=[Depends(auth.require_owner)])


def backup_page(request: Request, session: Session, status: int = 200, **more):
    total = len(recipes.list_recipes(session, Role.owner))
    context = {"role": Role.owner, "total": total, **more}
    return templates.TemplateResponse(request, "backup.html", context, status_code=status)


@backups.get("", response_class=HTMLResponse)
def show_backup(request: Request, session: Db):
    return backup_page(request, session)


@backups.get("/stahnout")
def download_backup():
    return agents.backup_response()


@backups.post("", response_class=HTMLResponse)
def restore_backup(
    request: Request, session: Db, soubor: Annotated[UploadFile | None, File()] = None
):
    try:
        if not soubor or not soubor.filename:
            raise backup.BackupError("no file")
        result = backup.restore(session, soubor.file)
    except backup.BackupError:
        error = "Tenhle soubor není záloha z Ochutnáno, nebo je poškozený."
        return backup_page(request, session, 422, error=error)
    return backup_page(request, session, result=result)


app.include_router(backups)
