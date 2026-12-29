# TagMyImage

A small game for adding Wikidata `depicts` (P180) statements to Wikimedia
Commons files. It uses Wikimedia OAuth 2.0 for live edits; demo mode is enabled
by default and never sends edit requests.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py
```

Open <http://localhost:5000>. To make real edits, register an OAuth 2.0 consumer
on Meta-Wiki with the callback URL in `OAUTH_REDIRECT_URI`, set the client ID
and secret in `.env`, sign in, and turn off **Demo mode**. Do not commit `.env`.
Use HTTPS and set `COOKIE_SECURE=true` in deployment.

## Toolforge / production

Set `SECRET_KEY`, OAuth credentials, an HTTPS `OAUTH_REDIRECT_URI`, a descriptive
`USER_AGENT` with a contact URL, and a persistent writable `DATABASE_PATH`.
Install dependencies from `requirements.txt` and serve with:

```bash
gunicorn --bind 0.0.0.0:8000 app:app
```

`DEFAULT_CATEGORY` can be set to a Commons category such as
`Category:Heritage_monuments_in_India`. The game samples from a batch of up to
500 category files, then loads each file's metadata and current P180 claims.
The daily leaderboard and server-side OAuth tokens are stored in SQLite.

## Game and API

- `GET /api/image?category=Category:...` gets a random file sample, metadata,
  categories, and existing depicts item IDs.
- `GET /api/search?q=...&language=en` searches Wikidata items.
- `GET /api/categories?q=...` searches Commons categories for photo-category
  autocomplete.
- `POST /api/save` accepts 1–5 distinct QIDs, verifies the current image from
  the server session, and either records demo points or creates P180 claims.
- `POST /api/skip`, `POST /api/mode`, `GET /api/session`, and
  `GET /api/leaderboard` support the game UI.
- `GET /login`, `GET /oauth/callback`, and `POST /logout` handle Wikimedia
  sign-in and session cleanup.

For live edits, the backend obtains a Commons CSRF token and submits
`wbcreateclaim` with a MediaInfo entity ID (`M<pageid>`). It avoids adding an
item already present on the file. The OAuth access token stays server-side.

## Checks

Run the focused tests with `python -m unittest discover -s tests`.
