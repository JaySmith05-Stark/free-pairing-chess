from __future__ import annotations

import json
import re
import sqlite3
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from compliance import AuditLog, resolve_tournament_config
from engine import Participant, SwissEngine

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
                current_round INTEGER NOT NULL DEFAULT 0,
                config_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS participants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
                tpn INTEGER NOT NULL,
                name TEXT NOT NULL,
                rating INTEGER NOT NULL DEFAULT 1200,
                group_tag TEXT NOT NULL DEFAULT '',
                score REAL NOT NULL DEFAULT 0.0,
                color_history TEXT NOT NULL DEFAULT '',
                received_bye INTEGER NOT NULL DEFAULT 0,
                UNIQUE (tournament_id, tpn)
            );

            CREATE TABLE IF NOT EXISTS rounds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
                round_num INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (tournament_id, round_num)
            );

            CREATE TABLE IF NOT EXISTS pairings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                round_id INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
                tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
                board INTEGER NOT NULL,
                white_tpn INTEGER REFERENCES participants(tpn),
                black_tpn INTEGER REFERENCES participants(tpn),
                result TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT 'Generated'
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


def _normalize_participants(raw_list: list[dict] | None) -> list[dict]:
    if not raw_list:
        return []
    cleaned: list[dict] = []
    for idx, item in enumerate(raw_list, start=1):
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        try:
            rating = int(item.get("rating", 1200))
        except (TypeError, ValueError):
            rating = 1200
        group_tag = str(item.get("group_tag", item.get("group", ""))).strip()
        cleaned.append(
            {
                "tpn": int(item.get("tpn") or idx),
                "name": name,
                "rating": rating,
                "group_tag": group_tag,
            }
        )
    return cleaned


def _get_tournament_detail(conn: sqlite3.Connection, tournament_id: int) -> dict | None:
    t = conn.execute("SELECT * FROM tournaments WHERE id = ?", (tournament_id,)).fetchone()
    if not t:
        return None

    participants = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, tpn, name, rating, group_tag, score, color_history, received_bye
            FROM participants
            WHERE tournament_id = ?
            ORDER BY score DESC, rating DESC, tpn ASC
            """,
            (tournament_id,),
        ).fetchall()
    ]

    rounds = [
        dict(r)
        for r in conn.execute(
            "SELECT id, round_num, status, created_at FROM rounds WHERE tournament_id = ? ORDER BY round_num ASC",
            (tournament_id,),
        ).fetchall()
    ]

    pairings = [
        dict(r)
        for r in conn.execute(
            """
            SELECT p.id, p.round_id, r.round_num, p.board,
                   p.white_tpn, pw.name AS white_name, pw.rating AS white_rating,
                   p.black_tpn, pb.name AS black_name, pb.rating AS black_rating,
                   p.result, p.note
            FROM pairings p
            JOIN rounds r ON r.id = p.round_id
            LEFT JOIN participants pw ON pw.tournament_id = p.tournament_id AND pw.tpn = p.white_tpn
            LEFT JOIN participants pb ON pb.tournament_id = p.tournament_id AND pb.tpn = p.black_tpn
            WHERE p.tournament_id = ?
            ORDER BY r.round_num DESC, p.board ASC
            """,
            (tournament_id,),
        ).fetchall()
    ]

    audit_events = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, timestamp, event_type, round_num, description, actor, metadata_json
            FROM audit_events
            WHERE tournament_id = ?
            ORDER BY id DESC
            """,
            (tournament_id,),
        ).fetchall()
    ]

    detail = dict(t)
    detail["config"] = json.loads(detail.pop("config_json") or "{}")
    detail["participants"] = participants
    detail["rounds"] = rounds
    detail["pairings"] = pairings
    detail["audit_events"] = audit_events
    return detail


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
                    SELECT t.id, t.name, t.organizer, t.venue, t.preset_id, t.effective_format,
                           t.compliance_tier, t.modified, t.rounds, t.current_round, t.created_at,
                           COUNT(p.id) AS participant_count
                    FROM tournaments t
                    LEFT JOIN participants p ON p.tournament_id = t.id
                    GROUP BY t.id
                    ORDER BY t.id DESC
                    """
                ).fetchall()
            self._send_json({"tournaments": [dict(r) for r in rows]})
            return

        match = re.fullmatch(r"/api/tournaments/(\d+)", path)
        if match:
            tid = int(match.group(1))
            with get_conn() as conn:
                detail = _get_tournament_detail(conn, tid)
            if not detail:
                self._send_json({"error": "Tournament not found"}, status=404)
                return
            self._send_json(detail)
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
            roster = _normalize_participants(data.get("participants"))
            num_participants = data.get("num_participants")
            if num_participants is None and roster:
                num_participants = len(roster)

            try:
                resolved = resolve_tournament_config(
                    preset_id=data["preset_id"],
                    format_override=data.get("format_override"),
                    overrides=data.get("overrides"),
                    num_participants=num_participants,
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
            name = (data.get("name") or "Untitled Tournament").strip() or "Untitled Tournament"
            audit.record(
                event_type="TOURNAMENT_CREATED",
                round_num=0,
                description=f"Created '{name}' ({resolved['compliance_tier']}) with {len(roster)} participants.",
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
                        name,
                        (data.get("organizer") or "").strip(),
                        (data.get("venue") or "").strip(),
                        resolved["preset_id"],
                        resolved["effective_format"],
                        resolved["compliance_tier"],
                        1 if resolved["modified"] else 0,
                        rounds,
                        json.dumps(resolved),
                    ),
                )
                tournament_id = cur.lastrowid

                for idx, p in enumerate(roster, start=1):
                    conn.execute(
                        """
                        INSERT INTO participants (tournament_id, tpn, name, rating, group_tag)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (tournament_id, idx, p["name"], p["rating"], p["group_tag"]),
                    )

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

                detail = _get_tournament_detail(conn, tournament_id)

            self._send_json({"id": tournament_id, "resolved": resolved, "tournament": detail}, status=201)
            return

        gen_match = re.fullmatch(r"/api/tournaments/(\d+)/generate-round", path)
        if gen_match:
            tid = int(gen_match.group(1))
            with get_conn() as conn:
                t = conn.execute("SELECT * FROM tournaments WHERE id = ?", (tid,)).fetchone()
                if not t:
                    self._send_json({"error": "Tournament not found"}, status=404)
                    return

                next_round = int(t["current_round"]) + 1
                if next_round > int(t["rounds"]):
                    self._send_json({"error": "All scheduled rounds have already been generated."}, status=400)
                    return

                rows = conn.execute(
                    "SELECT tpn, name, rating, score, color_history, received_bye FROM participants WHERE tournament_id = ? ORDER BY tpn ASC",
                    (tid,),
                ).fetchall()
                if len(rows) < 2:
                    self._send_json({"error": "Add at least 2 participants before generating pairings."}, status=400)
                    return

                participants = [
                    Participant(
                        tpn=r["tpn"],
                        name=r["name"],
                        rating=r["rating"],
                        score=r["score"],
                        color_history=list(r["color_history"]),
                        received_bye=bool(r["received_bye"]),
                    )
                    for r in rows
                ]

                engine = SwissEngine()
                pairings = engine.pair_round(participants, next_round)

                rcur = conn.execute(
                    "INSERT INTO rounds (tournament_id, round_num, status) VALUES (?, ?, 'open')",
                    (tid, next_round),
                )
                round_id = rcur.lastrowid

                for board_idx, pair in enumerate(pairings, start=1):
                    white_tpn = pair.white.tpn if getattr(pair, "white", None) else None
                    black_tpn = pair.black.tpn if getattr(pair, "black", None) else None
                    is_bye = black_tpn is None
                    conn.execute(
                        """
                        INSERT INTO pairings (round_id, tournament_id, board, white_tpn, black_tpn, result, note)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            round_id,
                            tid,
                            board_idx,
                            white_tpn,
                            black_tpn,
                            "1-0F" if is_bye else "",
                            "Bye" if is_bye else "Generated",
                        ),
                    )
                    if is_bye and white_tpn is not None:
                        conn.execute(
                            "UPDATE participants SET score = score + 1.0, received_bye = 1 WHERE tournament_id = ? AND tpn = ?",
                            (tid, white_tpn),
                        )

                conn.execute("UPDATE tournaments SET current_round = ? WHERE id = ?", (next_round, tid))

                audit = AuditLog()
                ev = audit.record(
                    event_type="ROUND_GENERATED",
                    round_num=next_round,
                    description=f"Generated Round {next_round} ({len(pairings)} boards).",
                )
                conn.execute(
                    """
                    INSERT INTO audit_events (tournament_id, timestamp, event_type, round_num, description, actor, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (tid, ev.timestamp, ev.event_type, ev.round_num, ev.description, ev.actor, json.dumps(ev.metadata)),
                )

                detail = _get_tournament_detail(conn, tid)

            self._send_json({"round_num": next_round, "tournament": detail}, status=201)
            return

        res_match = re.fullmatch(r"/api/pairings/(\d+)/result", path)
        if res_match:
            pid = int(res_match.group(1))
            result = str(data.get("result", "")).strip()
            if result not in {"1-0", "0.5-0.5", "0-1"}:
                self._send_json({"error": "Invalid result. Use 1-0, 0.5-0.5, or 0-1."}, status=400)
                return

            with get_conn() as conn:
                p = conn.execute("SELECT * FROM pairings WHERE id = ?", (pid,)).fetchone()
                if not p:
                    self._send_json({"error": "Pairing not found"}, status=404)
                    return

                tid = int(p["tournament_id"])
                conn.execute("UPDATE pairings SET result = ?, note = 'Recorded' WHERE id = ?", (result, pid))

                # Recompute scores from recorded pairings (idempotent on edits)
                conn.execute("UPDATE participants SET score = 0.0 WHERE tournament_id = ?", (tid,))
                recorded = conn.execute(
                    "SELECT white_tpn, black_tpn, result FROM pairings WHERE tournament_id = ? AND result != ''",
                    (tid,),
                ).fetchall()
                for row in recorded:
                    r = row["result"]
                    w_tpn, b_tpn = row["white_tpn"], row["black_tpn"]
                    if r in {"1-0", "1-0F"} and w_tpn is not None:
                        conn.execute("UPDATE participants SET score = score + 1.0 WHERE tournament_id = ? AND tpn = ?", (tid, w_tpn))
                    elif r == "0-1" and b_tpn is not None:
                        conn.execute("UPDATE participants SET score = score + 1.0 WHERE tournament_id = ? AND tpn = ?", (tid, b_tpn))
                    elif r == "0.5-0.5":
                        if w_tpn is not None:
                            conn.execute("UPDATE participants SET score = score + 0.5 WHERE tournament_id = ? AND tpn = ?", (tid, w_tpn))
                        if b_tpn is not None:
                            conn.execute("UPDATE participants SET score = score + 0.5 WHERE tournament_id = ? AND tpn = ?", (tid, b_tpn))

                rnum_row = conn.execute("SELECT round_num FROM rounds WHERE id = ?", (p["round_id"],)).fetchone()
                rnum = int(rnum_row["round_num"]) if rnum_row else 0
                audit = AuditLog()
                ev = audit.record(
                    event_type="RESULT_EDIT",
                    round_num=rnum,
                    description=f"Board {p['board']} set to {result}.",
                )
                conn.execute(
                    """
                    INSERT INTO audit_events (tournament_id, timestamp, event_type, round_num, description, actor, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (tid, ev.timestamp, ev.event_type, ev.round_num, ev.description, ev.actor, json.dumps(ev.metadata)),
                )

                detail = _get_tournament_detail(conn, tid)

            self._send_json({"tournament": detail})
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
