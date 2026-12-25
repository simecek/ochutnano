# Připojení agenta

Agent potřebuje dvě věci:

- **adresu:** `https://TVOJE-APLIKACE.fastapicloud.dev/mcp`
- **klíč:** hodnotu `API_KEY`, kterou sis uložil při nastavování

Klíč dovolí všechno kromě mazání receptů, takže ho nedávej kamarádům ani ho nikam nevkládej do
chatu. V ukázkách nahraď `TVOJE-APLIKACE` svojí adresou.

## Claude na webu a v aplikaci

1. Otevři [claude.ai/customize/connectors](https://claude.ai/customize/connectors).
2. Klikni na **+ Add** → **Add custom connector**, vlož adresu a pokračuj přes **Continue**.
3. U **Sign-in method** vyber **API key**, vlož klíč a u **Send as** zvol **Authorization: Bearer**.
4. Klikni na **Add**.

Ve firemním účtu (Team, Enterprise) může konektor přidat jen správce a používali by ho všichni. Pro
soukromou sbírku použij osobní účet.

## Claude Code

Příkaz se zeptá na klíč, aby nezůstal v historii terminálu. Pro macOS (zsh):

```bash
read -rs "KEY?API key: " && claude mcp add --scope user --transport http ochutnano https://TVOJE-APLIKACE.fastapicloud.dev/mcp --header "Authorization: Bearer $KEY"; unset KEY
```

V bashi na Linuxu začni příkaz místo toho takhle: `read -rsp "API key: " KEY && claude mcp add …`

Pak otevři novou session. Když spouštíš `claude -p` ze skriptu, nastav
`MCP_CONNECTION_NONBLOCKING=0`, jinak může začít dřív, než se nástroje načtou.

## Codex

Do `~/.codex/config.toml` přidej:

```toml
[mcp_servers.ochutnano]
url = "https://TVOJE-APLIKACE.fastapicloud.dev/mcp"
bearer_token_env_var = "OCHUTNANO_API_KEY"
```

Klíč nastav jako proměnnou prostředí `OCHUTNANO_API_KEY`.

## Cursor

Do `~/.cursor/mcp.json` přidej:

```json
{
  "mcpServers": {
    "ochutnano": {
      "url": "https://TVOJE-APLIKACE.fastapicloud.dev/mcp",
      "headers": { "Authorization": "Bearer ${env:OCHUTNANO_API_KEY}" }
    }
  }
}
```

Klíč nastav jako proměnnou prostředí `OCHUTNANO_API_KEY`. Cursor tě nejspíš požádá, abys nový server
schválil.

## Gemini CLI

Do `~/.gemini/settings.json` přidej (klíč je tu napsaný přímo, soubor proto nikomu neposílej):

```json
{
  "mcpServers": {
    "ochutnano": {
      "httpUrl": "https://TVOJE-APLIKACE.fastapicloud.dev/mcp",
      "headers": { "Authorization": "Bearer SEM_VLOŽ_KLÍČ" }
    }
  }
}
```

## Ostatní

- **Jiný agent s MCP:** hledej „remote“ nebo „streamable HTTP“ server a možnost přidat hlavičku
  `Authorization: Bearer <klíč>`.
- **ChatGPT** připojit nejde, vlastní klíče nepodporuje.
- **Agent bez MCP** může použít REST API na `/api` se stejnou hlavičkou. Popis je na
  `/api/openapi.json`.

Stav z prosince 2026: Claude Code přidal skutečné recepty. U Gemini CLI je ověřené připojení, u
Codexu jen to, že nastavení přijme. Ostatní postupy vyzkoušené nejsou, Cursoru se navíc nepodařilo
ověřit dokumentaci.

## Automatická záloha

Celou sbírku stáhneš i příkazem, takže ji může pravidelně ukládat skript nebo agent:

```bash
curl -fsS -H "Authorization: Bearer $OCHUTNANO_API_KEY" -o "ochutnano-$(date +%F).zip" https://TVOJE-APLIKACE.fastapicloud.dev/api/backup
```

## Co agentovi říct

- „Přidej tenhle recept do ochutnáno: *odkaz*“
- „Přidej recept z téhle fotky kuchařky a označ ho jako soukromý.“
- „Co mám v ochutnáno s čočkou a jde to do 40 minut?“
- „Dneska jsem vařil dhal. Připiš do poznámky, že příště stačí míň oleje.“
- „Připrav nákupní seznam na dhal pro 6 lidí.“ S připojeným [MCP Rohlíku](https://www.rohlik.cz/en-CZ/mcp-docs)
  může rovnou naplnit košík.

**Instagram a Facebook** jednoduché čtečky stránek často odmítnou. Použij agenta, který umí ovládat
prohlížeč, nebo mu text receptu vlož do chatu.
