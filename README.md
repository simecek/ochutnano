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

## Connecting an agent

Any agent that supports MCP over HTTP can use the collection:

- address: `https://ochutnano.fastapicloud.dev/mcp`
- header: `Authorization: Bearer <API_KEY>`

Claude Code (asks for the key, so it does not end up in the terminal history):

```bash
read -rs "KEY?API key: " && claude mcp add --scope user --transport http ochutnano https://ochutnano.fastapicloud.dev/mcp --header "Authorization: Bearer $KEY"; unset KEY
```

When running `claude -p` from a script, set `MCP_CONNECTION_NONBLOCKING=0`, otherwise it may start
before the tools are available.

Agents without MCP can use the REST API at `/api` with the same header. It describes itself at
`/api/openapi.json`.
