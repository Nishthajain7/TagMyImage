import os
import re
import secrets
from datetime import UTC, datetime
from urllib.parse import urlencode

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from database import Database
from wikimedia import WikimediaAPI, WikimediaError

load_dotenv()


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "local-development-key-change-me"),
        DATABASE=os.getenv("DATABASE_PATH", "TagMyImage.sqlite3"),
        DEFAULT_CATEGORY=os.getenv(
            "DEFAULT_CATEGORY", "Category:Files_with_no_depicts_statement"
        ),
        USER_AGENT=os.getenv(
            "USER_AGENT",
            "TagMyImage/1.0 (https://example.org; contact: admin@example.org)",
        ),
        OAUTH_CLIENT_ID=os.getenv("OAUTH_CLIENT_ID", ""),
        OAUTH_CLIENT_SECRET=os.getenv("OAUTH_CLIENT_SECRET", ""),
        OAUTH_REDIRECT_URI=os.getenv("OAUTH_REDIRECT_URI", ""),
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 7,
    )
    if test_config:
        app.config.update(test_config)
    if app.config["SECRET_KEY"] == "local-development-key-change-me" and not app.testing:
        app.logger.warning("Set SECRET_KEY in the environment before deployment.")

    database = Database(app.config["DATABASE"])
    database.initialize()

    def api_client(access_token=None):
        return WikimediaAPI(app.config["USER_AGENT"], access_token=access_token)

    def access_token():
        auth_id = session.get("auth_id")
        if not auth_id:
            return None
        token_data = database.get_oauth_token(auth_id)
        if not token_data:
            session.pop("auth_id", None)
            session.pop("username", None)
            return None
        if token_data["expires_at"] and token_data["expires_at"] <= datetime.now(
            UTC
        ).timestamp() + 30:
            if not token_data["refresh_token"]:
                database.delete_oauth_token(auth_id)
                session.pop("auth_id", None)
                session.pop("username", None)
                return None
            try:
                refreshed = api_client().refresh_oauth_token(
                    app.config["OAUTH_CLIENT_ID"],
                    app.config["OAUTH_CLIENT_SECRET"],
                    token_data["refresh_token"],
                )
                database.save_oauth_token(auth_id, refreshed)
                token_data = refreshed
            except WikimediaError:
                app.logger.warning("Wikimedia OAuth token refresh failed.")
                database.delete_oauth_token(auth_id)
                session.pop("auth_id", None)
                session.pop("username", None)
                return None
        return token_data["access_token"]

    def require_same_origin_request():
        if request.headers.get("X-Requested-With") != "fetch":
            return jsonify(error="Invalid request."), 400
        return None

    @app.after_request
    def set_cookie_policy(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' https://*.wikimedia.org data:; "
            "style-src 'self' https://googleapis.com; "
            "font-src 'self' https://gstatic.com; "
            "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self' https://wikimedia.org"
        )
        return response

    @app.get("/")
    def index():
        session.permanent = True
        session.setdefault("demo_mode", True)
        session.setdefault("score", 0)
        session.setdefault("streak", 0)
        session.setdefault("player_id", secrets.token_hex(4))
        return render_template(
            "index.html",
            username=session.get("username"),
            demo_mode=session.get("demo_mode", True),
            default_category=app.config["DEFAULT_CATEGORY"],
        )

    @app.get("/api/image")
    def get_image():
        category = request.args.get("category", app.config["DEFAULT_CATEGORY"]).strip()
        if (
            not category.startswith("Category:")
            or len(category) > 200
            or "\n" in category
        ):
            return jsonify(error="Enter a valid Commons category name."), 400
        try:
            image = api_client().random_image(category)
        except WikimediaError as exc:
            app.logger.warning("Could not load Commons image: %s", exc)
            return jsonify(error="Could not load an image from that category."), 502

        if not image:
            return jsonify(error="No images were found in that category."), 404
        session["current_image"] = {
            "pageid": image["pageid"],
            "title": image["title"],
        }
        return jsonify(image)

    @app.get("/api/search")
    def search_items():
        query = request.args.get("q", "").strip()
        language = request.args.get("language", "en").strip().lower()
        if not query:
            return jsonify(items=[])
        if len(query) > 100 or not re.fullmatch(r"[a-z]{2,12}", language):
            return jsonify(error="Invalid search query or language."), 400
        try:
            items = api_client().search_wikidata(query, language)
        except WikimediaError as exc:
            app.logger.warning("Wikidata search failed: %s", exc)
            return jsonify(error="Wikidata search is temporarily unavailable."), 502
        return jsonify(items=items)

    @app.get("/api/categories")
    def search_categories():
        query = request.args.get("q", "").strip()
        if not query:
            return jsonify(categories=[])
        if len(query) > 200 or "\n" in query:
            return jsonify(error="Invalid category search."), 400
        try:
            categories = api_client().search_categories(query)
        except WikimediaError as exc:
            app.logger.warning("Commons category search failed: %s", exc)
            return jsonify(error="Commons category search is temporarily unavailable."), 502
        return jsonify(categories=categories)

    @app.get("/api/session")
    def get_session():
        return jsonify(
            username=session.get("username"),
            demo_mode=session.get("demo_mode", True),
            live_available=bool(access_token()),
            score=session.get("score", 0),
            streak=session.get("streak", 0),
            multiplier=1 + max(session.get("streak", 0) - 1, 0) // 5,
        )

    @app.post("/api/mode")
    def set_mode():
        invalid = require_same_origin_request()
        if invalid:
            return invalid
        data = request.get_json(silent=True) or {}
        demo_mode = data.get("demo_mode")
        if not isinstance(demo_mode, bool):
            return jsonify(error="Choose demo or live mode."), 400
        if not demo_mode and not access_token():
            return jsonify(error="Sign in with Wikimedia to enable live edits."), 401
        session["demo_mode"] = demo_mode
        return jsonify(demo_mode=demo_mode)

    @app.post("/api/skip")
    def skip_image():
        invalid = require_same_origin_request()
        if invalid:
            return invalid
        session["streak"] = 0
        session.pop("current_image", None)
        return jsonify(ok=True, streak=0, multiplier=1)

    @app.post("/api/save")
    def save_depicts():
        invalid = require_same_origin_request()
        if invalid:
            return invalid
        current_image = session.get("current_image")
        if not current_image:
            return jsonify(error="Load an image before saving tags."), 409
        data = request.get_json(silent=True) or {}
        item_ids = data.get("item_ids")
        if (
            not isinstance(item_ids, list)
            or not 1 <= len(item_ids) <= 5
            or any(
                not isinstance(item, str)
                or not re.fullmatch(r"Q[1-9]\d*", item)
                for item in item_ids
            )
            or len(set(item_ids)) != len(item_ids)
        ):
            return jsonify(error="Choose 1 to 5 distinct Wikidata items."), 400

        live = not session.get("demo_mode", True)
        token = access_token() if live else None
        if live and not token:
            return jsonify(error="Sign in again before making live edits."), 401
        client = api_client(token)
        added = []
        if live:
            try:
                added = client.add_depicts(
                    current_image["pageid"],
                    current_image["title"],
                    item_ids,
                )
            except WikimediaError as exc:
                app.logger.warning("Commons edit failed: %s", exc)
                return jsonify(error=str(exc)), 502
        else:
            added = item_ids

        if not added:
            return jsonify(error="No new depicts tags were added."), 409

        streak = session.get("streak", 0) + 1
        multiplier = 1 + (streak - 1) // 5
        points = len(added) * 10 * multiplier
        score = session.get("score", 0) + points
        session["streak"] = streak
        session["score"] = score
        if not session.get("player_id"):
            session["player_id"] = secrets.token_hex(4)
        name = session.get("username") or f"Player-{session['player_id']}"
        database.add_daily_score(
            datetime.now(UTC).date().isoformat(),
            session.get("username") or session["player_id"],
            name,
            points,
        )
        return jsonify(
            added=added,
            demo_mode=not live,
            points=points,
            score=score,
            streak=streak,
            multiplier=multiplier,
        )

    @app.get("/api/leaderboard")
    def leaderboard():
        return jsonify(
            date=datetime.now(UTC).date().isoformat(),
            entries=database.get_daily_leaderboard(
                datetime.now(UTC).date().isoformat()
            ),
        )

    @app.get("/login")
    def login():
        client_id = app.config["OAUTH_CLIENT_ID"]
        redirect_uri = app.config["OAUTH_REDIRECT_URI"] or url_for(
            "oauth_callback", _external=True
        )
        if not client_id or not app.config["OAUTH_CLIENT_SECRET"]:
            return (
                ("Wikimedia OAuth is not configured. Set OAUTH_CLIENT_ID and "
                "OAUTH_CLIENT_SECRET in the environment."),
                503,
            )
        state = secrets.token_urlsafe(32)
        session["oauth_state"] = state
        query = urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "state": state,
            }
        )
        return redirect(f"https://meta.wikimedia.org/w/rest.php/oauth2/authorize?{query}")

    @app.get("/oauth/callback")
    def oauth_callback():
        state = request.args.get("state")
        expected = session.pop("oauth_state", None)
        code = request.args.get("code")
        if not expected or not state or not secrets.compare_digest(expected, state):
            return "OAuth state validation failed. Please try signing in again.", 400
        if not code:
            return "Wikimedia sign-in was cancelled or failed.", 400
        redirect_uri = app.config["OAUTH_REDIRECT_URI"] or url_for(
            "oauth_callback", _external=True
        )
        try:
            client = api_client()
            token_data = client.exchange_oauth_code(
                app.config["OAUTH_CLIENT_ID"],
                app.config["OAUTH_CLIENT_SECRET"],
                code,
                redirect_uri,
            )
            profile = client.oauth_profile(token_data["access_token"])
        except WikimediaError as exc:
            app.logger.warning("Wikimedia OAuth failed: %s", exc)
            return "Could not complete Wikimedia sign-in. Please try again.", 502
        username = profile.get("username")
        if not username:
            return "Wikimedia did not return a username. Please try again.", 502
        auth_id = secrets.token_urlsafe(32)
        database.save_oauth_token(auth_id, token_data)
        session.clear()
        session["auth_id"] = auth_id
        session["username"] = username
        session["demo_mode"] = True
        session["score"] = 0
        session["streak"] = 0
        session["player_id"] = secrets.token_hex(4)
        session.permanent = True
        return redirect(url_for("index"))

    @app.post("/logout")
    def logout():
        auth_id = session.get("auth_id")
        if auth_id:
            database.delete_oauth_token(auth_id)
        session.clear()
        return redirect(url_for("index"))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
