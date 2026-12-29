import os
import sqlite3
import time
from contextlib import closing


class Database:
    def __init__(self, path):
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self):
        with closing(self.connect()) as connection:
            with connection:
                connection.executescript(
                    """
                CREATE TABLE IF NOT EXISTS daily_scores (
                    day TEXT NOT NULL,
                    player_key TEXT NOT NULL,
                    player_name TEXT NOT NULL,
                    points INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (day, player_key)
                );
                CREATE TABLE IF NOT EXISTS oauth_tokens (
                    auth_id TEXT PRIMARY KEY,
                    access_token TEXT NOT NULL,
                    refresh_token TEXT,
                    expires_at REAL
                );
                """
                )
        os.chmod(self.path, 0o600)

    def add_daily_score(self, day, player_key, player_name, points):
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    """
                INSERT INTO daily_scores (day, player_key, player_name, points, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(day, player_key) DO UPDATE SET
                    player_name = excluded.player_name,
                    points = daily_scores.points + excluded.points,
                    updated_at = excluded.updated_at
                """,
                    (day, player_key, player_name, points, int(time.time())),
                )

    def get_daily_leaderboard(self, day, limit=20):
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT player_name, points
                FROM daily_scores
                WHERE day = ?
                ORDER BY points DESC, updated_at ASC
                LIMIT ?
                """,
                (day, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def save_oauth_token(self, auth_id, token_data):
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    """
                INSERT INTO oauth_tokens (auth_id, access_token, refresh_token, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(auth_id) DO UPDATE SET
                    access_token = excluded.access_token,
                    refresh_token = excluded.refresh_token,
                    expires_at = excluded.expires_at
                    """,
                    (
                        auth_id,
                        token_data["access_token"],
                        token_data.get("refresh_token"),
                        token_data.get("expires_at"),
                    ),
                )

    def get_oauth_token(self, auth_id):
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT access_token, refresh_token, expires_at FROM oauth_tokens WHERE auth_id = ?",
                (auth_id,),
            ).fetchone()
            return dict(row) if row else None

    def delete_oauth_token(self, auth_id):
        with closing(self.connect()) as connection:
            with connection:
                connection.execute(
                    "DELETE FROM oauth_tokens WHERE auth_id = ?", (auth_id,)
                )
