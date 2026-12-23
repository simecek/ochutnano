# ochutnano
ochuť, náno! ochutná? no! první verze sbírky receptů ochuť, následovat budou verze mikro a mini

## Local development

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env
docker compose up -d --wait
uv run fastapi dev
```

Tests: `uv run pytest`. New migration after changing `app/models.py`:
`uv run alembic revision --autogenerate -m "what changed"`. Migrations are applied when the app starts.
