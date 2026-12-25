# ochutnano
ochuť, náno! ochutná? no! první verze sbírky receptů ochuť, následovat budou verze mikro a mini

Soukromá sbírka receptů pro jednoho kuchaře a jeho kamarády. Recepty nepřepisuješ ručně: pošleš
agentovi (třeba Claude) odkaz a řekneš „přidej tenhle recept do ochutnáno“.

- **Recept na jedné stránce:** fotka, ingredience, postup, tvoje poznámka a hodnocení
- **Tlačítko Ochutnáno:** zapíše, že jsi dnes vařil, a naposledy vařené recepty drží nahoře
- **Kamarádi** se přihlásí svým heslem a jen čtou, soukromé recepty vidí jen blízcí kamarádi
- **Záloha:** celá sbírka i s fotkami do jednoho souboru, ze kterého jde obnovit
- **Nákup:** agent si přečte recept i s poznámkou a může podle něj nakoupit, třeba přes MCP Rohlíku

## Návody

- **[Chci vlastní kopii](docs/vlastni-kopie.md):** krok za krokem, zdarma a bez programování
- **[Připojení agenta](docs/agenti.md):** Claude, Codex, Cursor a další

## Vývoj na vlastním počítači

Potřebuješ [uv](https://docs.astral.sh/uv/) a Docker.

```bash
cp .env.example .env
docker compose up -d --wait
uv run fastapi dev
```

Otevři http://localhost:8000 a přihlas se heslem ze souboru `.env`.

- **Testy:** `uv run pytest` (potřebují databázi v Dockeru, ale vytvoří si v ní vlastní kopii)
- **Změna databáze:** po úpravě `app/models.py` spusť
  `uv run alembic revision --autogenerate -m "co se změnilo"`. Migrace se provedou samy při startu.
- **Jak je aplikace navržená a proč:** [PLAN.md](PLAN.md) (anglicky)

Licence: [Apache 2.0](LICENSE), písmo Hanken Grotesk má [vlastní licenci](app/static/fonts/OFL.txt).
