"""The door for agents: an MCP server at /mcp and the same functions as a REST API at /api.

Both need the header "Authorization: Bearer <API_KEY>" and act with the owner's rights.
The one exception is uploading a photo, which also works with a temporary signed address,
because an agent connected over MCP does not know the key."""

import hashlib
import hmac
import time
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.openapi.utils import get_openapi
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlmodel import Session
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse
from starlette.types import Receive, Scope, Send

from app import backup, photos, recipes
from app import schemas as s
from app.config import settings
from app.db import get_engine

INSTRUCTIONS = """\
Ochutnáno is one person's private collection of kitchen recipes, written in Czech.

Adding a recipe from a web page: read the page yourself, then call add_recipe once with
everything, including source_url and photo_url. Look for schema.org Recipe data (JSON-LD) in the
page first, it is the most reliable source.
- Write in Czech. Translate recipes from other languages.
- Use metric units (g, ml, °C) and Czech kitchen measures (lžíce, lžička, hrnek, špetka).
- Keep every ingredient and amount exactly as in the source. If something is missing, leave it out;
  never invent amounts, times or servings.
- The user shops from the ingredient list, so everything the steps use must be in it, even when
  the source forgot it (broth, oil, salt). List such items without an amount.
- Describe the steps briefly in your own words, without stories, adverts or nutrition.
- If you cannot open the page (common with Instagram and Facebook), use a browser if you have one.
  Otherwise ask the user to paste the text. Never reconstruct a recipe from memory.
- If the photo is a file on your computer (the user's own picture, for example), add the recipe
  first, then call get_photo_upload_url and send the file there.
- Afterwards give the user the recipe's url and mention anything that was unclear or missing.

Cooking or shopping: get_recipe also returns the user's note. It says what they change about the
recipe, so take it into account, for example when making a shopping list. Amounts are for the
given number of servings; recalculate them yourself if the user wants a different number."""

Slug = Annotated[str, Field(description="The recipe's slug, as returned by search_recipes.")]


# --- The key ---


def key_is_valid(authorization: str | None) -> bool:
    scheme, _, key = (authorization or "").partition(" ")
    if not settings.api_key or scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(key.strip().encode(), settings.api_key.strip().encode())


def require_key(request: Request) -> None:
    if not key_is_valid(request.headers.get("authorization")):
        raise HTTPException(401, "Missing or wrong API key", headers={"WWW-Authenticate": "Bearer"})


# --- Temporary addresses for uploading a photo ---

UPLOAD_SECONDS = 15 * 60


def _sign_upload(slug: str, expires: int) -> str:
    # Starts differently than the login cookie, so one can never be used as the other.
    # Covers the API key, so changing the key also ends the addresses given out with it.
    message = f"photo-upload\n{slug}\n{expires}\n{settings.api_key}".encode()
    return hmac.new(settings.session_secret.encode(), message, hashlib.sha256).hexdigest()


def make_upload_token(slug: str) -> str:
    expires = int(time.time()) + UPLOAD_SECONDS
    return f"{expires}.{_sign_upload(slug, expires)}"


def upload_token_is_valid(slug: str, token: str) -> bool:
    expires, _, signature = token.partition(".")
    if not settings.session_secret or not settings.api_key:
        return False
    if not (expires.isascii() and expires.isdigit() and len(expires) < 12):
        return False
    if int(expires) < time.time():
        return False
    return hmac.compare_digest(signature.encode(), _sign_upload(slug, int(expires)).encode())


def require_key_or_token(request: Request, slug: str, token: str = "") -> None:
    if not upload_token_is_valid(slug, token):
        require_key(request)


# --- MCP ---


def run(work: Callable[[Session], dict]) -> dict:
    if not settings.database_url:
        raise ToolError("The database is not connected.")
    try:
        with Session(get_engine()) as session:
            return work(session)
    except (recipes.NotFound, recipes.Conflict) as error:
        raise ToolError(str(error)) from error


READS = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITES = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
CHANGES = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
)


def search_recipes(
    query: Annotated[
        str,
        Field(
            description="Words to look for in titles, tags, descriptions and ingredients. All must "
            "match; accents do not matter. Try word stems, because Czech words change "
            "their endings ('cock' finds čočka and čočky). Empty returns all recipes."
        ),
    ] = "",
) -> dict:
    """Find recipes in the collection. Returns short entries; use get_recipe for the details."""
    return run(lambda session: {"recipes": recipes.search(session, query)})


def get_recipe(slug: Slug) -> dict:
    """Get one whole recipe: ingredients, steps, servings, the user's own note and rating, and
    when it was cooked. The note may change ingredients or amounts, so always take it into account."""
    return run(lambda session: recipes.details(session, slug))


def add_recipe(
    title: s.Title,
    ingredients: s.Ingredients,
    steps: s.Steps,
    description: s.Description | None = None,
    tags: s.Tags | None = None,
    time_minutes: s.Minutes | None = None,
    servings: s.Servings | None = None,
    source_url: s.SourceUrl | None = None,
    photo_url: s.PhotoUrl | None = None,
    private: s.Private = False,
    note: s.Note | None = None,
    rating: s.Rating | None = None,
) -> dict:
    """Add a recipe, everything in one call. In Czech and metric units, translated if needed.
    A page that was added before is not added twice: you get the existing recipe back.
    If the photo cannot be downloaded, the recipe is still saved and the result says so."""
    data = s.RecipeIn(
        title=title,
        ingredients=ingredients,
        steps=steps,
        description=description,
        tags=tags or [],
        time_minutes=time_minutes,
        servings=servings,
        source_url=source_url,
        photo_url=photo_url,
        private=private,
        note=note,
        rating=rating,
    )
    return run(lambda session: recipes.add(session, data))


def update_recipe(
    slug: Slug,
    title: s.Title | None = None,
    description: s.Description | None = None,
    tags: s.Tags | None = None,
    time_minutes: s.Minutes | None = None,
    servings: s.Servings | None = None,
    ingredients: s.Ingredients | None = None,
    steps: s.Steps | None = None,
    source_url: s.SourceUrl | None = None,
    photo_url: s.PhotoUrl | None = None,
    private: s.Private | None = None,
    note: s.Note | None = None,
    rating: s.Rating | None = None,
) -> dict:
    """Change an existing recipe. Send only the fields to change; the others stay as they are.
    A sent field replaces the old value completely, so to change one ingredient or to add to the
    note, call get_recipe first and send the whole new list or text.
    Change note, rating and private only when the user asks for it. When the user says what they
    would do differently next time, put it in the note and leave the original recipe alone."""
    data = s.RecipeUpdate(
        title=title,
        description=description,
        tags=tags,
        time_minutes=time_minutes,
        servings=servings,
        ingredients=ingredients,
        steps=steps,
        source_url=source_url,
        photo_url=photo_url,
        private=private,
        note=note,
        rating=rating,
    )
    return run(lambda session: recipes.update(session, slug, data))


def mark_cooked(slug: Slug, date: s.CookedOn | None = None) -> dict:
    """Record that the user cooked this recipe ("Ochutnáno"), today or on another day.
    Only when the user says they cooked it. Counts once per day."""
    return run(lambda session: recipes.mark_cooked(session, slug, date))


def get_photo_upload_url(slug: Slug) -> dict:
    """Get a temporary address for uploading a photo file from your computer to a recipe.
    Use it when the photo has no public address; otherwise send photo_url to update_recipe.
    Then send the file itself, for example: curl -T photo.jpg "<upload_url>"
    The new photo replaces the old one. JPEG, PNG or WebP up to 15 MB."""
    if not settings.session_secret:
        raise ToolError("Uploading is off, because SESSION_SECRET is not set on the server.")
    recipe = run(lambda session: recipes.details(session, slug))
    base = settings.fastapi_public_url.rstrip("/")
    return {
        "upload_url": f"{base}/api/recipes/{slug}/photo?token={make_upload_token(slug)}",
        "method": "PUT",
        "expires_in_minutes": UPLOAD_SECONDS // 60,
        "replaces_existing_photo": recipe["has_photo"],
    }


def create_mcp_app() -> Starlette:
    """A new one for every start of the app, because it cannot be started twice."""
    server = MCPServer("ochutnano", title="Ochutnáno", instructions=INSTRUCTIONS)
    for function, annotations in (
        (search_recipes, READS),
        (get_recipe, READS),
        (add_recipe, WRITES),
        (update_recipe, CHANGES),
        (mark_cooked, WRITES),
        (get_photo_upload_url, CHANGES),
    ):
        server.tool(annotations=annotations)(function)
    return server.streamable_http_app(
        # No sessions: the app may go to sleep or run in several copies.
        stateless_http=True,
        json_response=True,
        # Protects local servers without a login. Here every request needs the key.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


class McpEndpoint:
    """Checks the key, then hands the request to the MCP app of the running application."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        if not key_is_valid(request.headers.get("authorization")):
            answer = JSONResponse(
                {"error": "Missing or wrong API key"}, 401, headers={"WWW-Authenticate": "Bearer"}
            )
            await answer(scope, receive, send)
            return
        await request.app.state.mcp(scope, receive, send)


# --- REST ---


def get_session():
    if not settings.database_url:
        raise HTTPException(503, "The database is not connected")
    with Session(get_engine()) as session:
        yield session


Db = Annotated[Session, Depends(get_session)]
api = APIRouter(prefix="/api", dependencies=[Depends(require_key)])


@api.get("/recipes", summary="Find recipes")
def api_search(session: Db, query: str = "") -> list[dict]:
    return recipes.search(session, query)


@api.post("/recipes", summary="Add a recipe")
def api_add(session: Db, recipe: s.RecipeIn) -> dict:
    return recipes.add(session, recipe)


@api.get("/recipes/{slug}", summary="Get a whole recipe")
def api_get(session: Db, slug: str) -> dict:
    return recipes.details(session, slug)


@api.patch("/recipes/{slug}", summary="Change only the fields that are sent")
def api_update(session: Db, slug: str, changes: s.RecipeUpdate) -> dict:
    return recipes.update(session, slug, changes)


@api.post("/recipes/{slug}/cooked", summary="Record that it was cooked, today by default")
def api_cooked(session: Db, slug: str, cooked: s.CookedIn | None = None) -> dict:
    return recipes.mark_cooked(session, slug, cooked.date if cooked else None)


upload = APIRouter(prefix="/api", dependencies=[Depends(require_key_or_token)])


@upload.put(
    "/recipes/{slug}/photo",
    summary="Upload a photo file; the request body is the file itself",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"image/*": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def api_upload_photo(request: Request, session: Db, slug: str) -> dict:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > photos.MAX_BYTES:
            raise HTTPException(413, "The photo is larger than 15 MB")
    try:
        return await run_in_threadpool(recipes.upload_photo, session, slug, bytes(data))
    except photos.PhotoError as error:
        raise HTTPException(422, f"The photo was not saved: {error}") from error


def backup_response() -> StreamingResponse:
    name = f"ochutnano-{recipes.today().isoformat()}.zip"
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return StreamingResponse(backup.export(), media_type="application/zip", headers=headers)


@api.get("/backup", summary="Download the whole collection as a ZIP")
def api_backup():
    return backup_response()


@api.get("/openapi.json", include_in_schema=False)
def api_description() -> dict:
    """Everything an agent without MCP needs to know."""
    return get_openapi(
        title="Ochutnáno",
        version="1",
        description=INSTRUCTIONS,
        routes=[*api.routes, *upload.routes],
    )
