from __future__ import annotations

import json
import sqlite3
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from compliance import AuditLog, resolve_tournament_config

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tournament_bureau.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tournaments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                organizer TEXT DEFAULT '',
                venue TEXT DEFAULT '',
                preset_id TEXT NOT NULL,
                effective_format TEXT NOT NULL,
                compliance_tier TEXT NOT NULL,
                modified INTEGER NOT NULL DEFAULT 0,
                rounds INTEGER NOT NULL,
                config_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                round_num INTEGER NOT NULL DEFAULT 0,
                description TEXT NOT NULL,
                actor TEXT NOT NULL DEFAULT 'arbiter',
                metadata_json TEXT NOT NULL DEFAULT '{}'
            );
            """
        )


class BureauHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def _send_json(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/tournaments":
            with get_conn() as conn:
                rows = conn.execute(
                    """
                    SELECT id, name, organizer, venue, preset_id, effective_format,
                           compliance_tier, modified, rounds, created_at
                    FROM tournaments
                    ORDER BY id DESC
                    """
                ).fetchall()
            self._send_json({"tournaments": [dict(r) for r in rows]})
            return
        super().do_GET()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        data = self._read_json()

        if path == "/api/resolve-config":
            try:
                resolved = resolve_tournament_config(
                    preset_id=data["preset_id"],
                    format_override=data.get("format_override"),
                    overrides=data.get("overrides"),
                    num_participants=data.get("num_participants"),
                )
            except (KeyError, ValueError) as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json(resolved)
            return

        if path == "/api/tournaments":
            try:
                resolved = resolve_tournament_config(
                    preset_id=data["preset_id"],
                    format_override=data.get("format_override"),
                    overrides=data.get("overrides"),
                    num_participants=data.get("num_participants"),
                )
            except (KeyError, ValueError) as exc:
                self._send_json({"error": str(exc)}, status=400)
                return

            if resolved["errors"]:
                self._send_json(
                    {"error": "Rule conflicts blocked creation.", "details": resolved["errors"]},
                    status=400,
                )
                return

            warnings = resolved["warnings"]
            acknowledged = bool(data.get("acknowledge_warnings", False))
            if warnings and not acknowledged:
                self._send_json(
                    {"error": "Warnings must be acknowledged before saving.", "warnings": warnings},
                    status=409,
                )
                return

            audit = AuditLog()
            audit.record(
                event_type="TOURNAMENT_CREATED",
                round_num=0,
                description=f"Created '{data.get('name', 'Untitled')}' ({resolved['compliance_tier']}).",
                metadata={"warnings_acknowledged": warnings if acknowledged else []},
            )

            rounds = int(
                data.get("rounds")
                or (resolved["parameters"].get("stage_1") or {}).get("rounds")
                or 5
            )

            with get_conn() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO tournaments (
                        name, organizer, venue, preset_id, effective_format,
                        compliance_tier, modified, rounds, config_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        data.get("name", "Untitled Tournament").strip() or "Untitled Tournament",
                        data.get("organizer", "").strip(),
                        data.get("venue", "").strip(),
                        resolved["preset_id"],
                        resolved["effective_format"],
                        resolved["compliance_tier"],
                        1 if resolved["modified"] else 0,
                        rounds,
                        json.dumps(resolved),
                    ),
                )
                tournament_id = cur.lastrowid
                for ev in audit.events:
                    conn.execute(
                        """
                        INSERT INTO audit_events (
                            tournament_id, timestamp, event_type, round_num,
                            description, actor, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            tournament_id,
                            ev.timestamp,
                            ev.event_type,
                            ev.round_num,
                            ev.description,
                            ev.actor,
                            json.dumps(ev.metadata),
                        ),
                    )

            self._send_json({"id": tournament_id, "resolved": resolved}, status=201)
            return

        self._send_json({"error": "Not found"}, status=404)


def main() -> None:
    init_db()
    server = ThreadingHTTPServer(("127.0.0.1", 8000), BureauHandler)
    print("Tournament Bureau running at http://127.0.0.1:8000/index.html")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
