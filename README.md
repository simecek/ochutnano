# ochutnano
ochuť, náno! ochutná? no! první verze sbírky receptů ochuť, následovat budou verze mikro a mini

## Local development

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env
docker compose up -d --wait
uv run fastapi dev
```

Then open http://localhost:8000 and log in with a password from `.env`.

Tests: `uv run pytest` (needs the Docker database, but uses its own copy). New migration after changing `app/models.py`:
`uv run alembic revision --autogenerate -m "what changed"`. Migrations are applied when the app starts.
