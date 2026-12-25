# ochutnano: plan

A personal recipe collection. Petr owns it, friends can read it. Recipes and UI in Czech.

## Why it exists
Pinterest and Google Keep failed because adding a recipe became too much work.
So **simplicity comes first**. Two things must work really well:

1. **Adding:** point any agent at a web page, say "add this recipe to ochutnano", done.
2. **Shopping:** an agent reads a recipe here and fills the cart through Rohlik's
   own MCP server (`https://mcp.rohlik.cz/mcp`). Shopping itself is NOT part of this app.

Our job is the tool for agents, not the agent. It must work with Claude Code, Codex,
Cursor and others, so nothing may be specific to one of them.

When in doubt, leave the feature out.

## Pages (Czech, must work well on a phone)
- **List:** photo cards, search, tags, rating, last cooked. Last cooked first, then never cooked ones,
  newest first.
- **Recipe:**
  - top left: name, short description, tags, time, servings; top right: photo
  - bottom left: ingredients; bottom right: method
  - on a phone these stack: photo, info, ingredients, method
  - **my note:** one free-text field, like pencil in a paper cookbook. Easy to edit in place.
  - **rating:** 1-5, one per recipe
  - **"Ochutnáno" button:** records that it was cooked today. Show count and dates; allow undo.
- **Edit form:** plain, for fixing mistakes, replacing the photo and the private switch.
  Agents do most of the adding. Deleting a recipe is here too, with a confirmation page.
- **Login:** one password field, long-lived cookie. Nothing is visible without logging in.

## Who sees what
The password decides the role. There are no user names or accounts.
- **Owner** (`APP_PASSWORD`): everything.
- **Friend** (`FRIEND_PASSWORD`, one shared by all friends): read only. Sees recipes, Petr's notes,
  ratings and cooking history, but no buttons or forms that change anything.
- **Good friend** (`GOOD_FRIEND_PASSWORD`, for close family): the same as a friend, but also sees
  private recipes.
- **Private recipes** (e.g. from a paid cookbook): a `private` switch on the recipe, shown to Petr
  as a "soukromé" badge. For an ordinary friend they do not exist: not in the list, search, tags or counts,
  and the recipe page and its photo return 404.
- It is a separate field, not an ordinary tag, so a typo in a tag cannot expose a recipe.
- Enforce both rules on the server, in one shared place, and test them. Hiding buttons is not enough.
- An empty password switches that login off. Changing it logs out everyone who used it.
  If two roles share a password, the one that would give friends more rights is off.
- `API_KEY` has owner rights. Friends get no agent access.

No nutrition, no individual user accounts, no recipe versions, no tracked changes to ingredients.
Petr does not do frontend or design: make the design decisions and show him the result.
Visual direction: warm, big bold title, large rounded photo, lots of white space.
Self-host fonts and check they include Czech diacritics.

Reference Petr likes (screenshot of a recipe page, 2026-12-23), to be inspired by, not copied:
- white page, dark warm brown text (not black), friendly geometric sans-serif
- title: very bold, uppercase, tight line spacing, centred in the left half, with a soft pink
  brush-like highlight behind the first line
- below it: pill badges (clock + "25min" on cream, tag on pale lilac), then a short centred description
- thin-bordered rounded card holding servings; accents in soft pink, lilac and leaf green
- right half: large photo with rounded corners
- a cream band separates the top from the bottom
- steps: orange-red number + bold step heading, plain text below
- differences: the reference uses tabs (Ingredients / Method / Nutrition). We show ingredients
  and method side by side, without nutrition. Servings is a plain number, no +/- (no rescaling).

## Stack
- Python, uv, FastAPI, Jinja2 templates, plain HTML forms. No JavaScript, npm or frontend build.
- Postgres on Neon (free plan), SQLModel, Alembic.
- Hosting: FastAPI Cloud, Hobby plan. The default ugly URL is fine.

## Data
- **recipe:** slug, title, description, tags, time_minutes, servings, ingredients, steps,
  source_url, rating, note, private (default false), created_at, updated_at.
  Only the title is required.
  - ingredients: list of plain text lines ("200 g hladké mouky"), with optional section headings.
    Plain text on purpose: adding never fails on parsing, and agents read it fine.
  - steps: list of text, each with an optional heading
- **cooked:** recipe, date
- **photo:** recipe, image bytes. Resize to about 1600 px WebP plus a small thumbnail.
  Serve with long cache headers.

## Agent access
REST API and MCP server over the same functions, both protected by one API key
(`Authorization: Bearer ...`). MCP over stateless streamable HTTP, because the app scales to zero.

Tools:
- `search_recipes`
- `get_recipe`: includes the note, so a shopping agent can take it into account
- `add_recipe`: everything in one call, including `photo_url` (the app downloads the photo).
  If `source_url` already exists, return the existing recipe instead of a duplicate.
  If the photo fails, still save the recipe and say so.
  Set `private` when the recipe comes from a book or another paid source, and tell Petr.
- `update_recipe`: only the fields given
- `mark_cooked`
- `get_photo_upload_url`: a signed address, valid for 15 minutes, for sending a photo file from
  the agent's computer. The agent never sees the API key.

No delete tool. Never overwrite the note or rating unless explicitly asked.
Tool descriptions must be good enough that an agent needs no other instructions:
keep recipes in Czech, translate foreign ones, convert to metric units.
`photo_url` is untrusted: allow only http(s) to public addresses, limit size, verify it is an image.

## Build order
1. Bare app with the database, deployed. Hosting is the least familiar part, so do it first.
2. Login with both roles, then the recipe page with one real recipe. Petr judges the design before anything else is built.
3. API and MCP. Test: an agent adds a real recipe from a Czech web page.
4. List, search, note, rating, Ochutnáno, edit form.
5. Backup: one ZIP with `recepty.json` and the photos, for the owner only. Restoring adds what is
   missing and never overwrites. Guides in `docs/` for agents and for running your own copy.

## Hosting notes (checked 2026-12-23)
- Apps scale to zero, and no persistent disk was found in the docs: no SQLite, no files on disk.
- Hobby includes 180 replica-hours a month. What happens above that is not documented.
  Do not add uptime pingers; block crawlers in robots.txt.
- The first visit after idling is slow, because both the app and Neon wake up.
- The Neon integration in the dashboard sets `DATABASE_URL`.
- Secrets to set in FastAPI Cloud: `APP_PASSWORD`, `FRIEND_PASSWORD`, `GOOD_FRIEND_PASSWORD`, `API_KEY`,
  `SESSION_SECRET`. Never commit them.
- Deploy with `uv run fastapi login` and `uv run fastapi deploy`, or link the GitHub repo
  so that every commit to main deploys.
- Region: FastAPI Cloud does not document it. Response times measured from Prague match AWS
  us-east-1 (N. Virginia), so the Neon project belongs there too, next to the app.
- Migrations run on every start (`app/db.py`), under a lock. If one fails, the app does not start,
  and FastAPI Cloud keeps the previous version running.
- Old and new versions run side by side during a deploy: add columns first, remove them later.
