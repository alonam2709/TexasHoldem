"""Persistent SQLite & text/JSON Hand History Logger.

Replaces the broken `HandLogList.java` (which never logged hands and overwrote plain text
with Java binary ObjectOutputStream data) with a clean SQLite database + human-readable export.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List


class HandHistoryStore:
    def __init__(self, db_path: str | Path = "data/hand_history.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hand_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'manual',
                    street TEXT NOT NULL,
                    hole_cards_json TEXT NOT NULL,
                    board_cards_json TEXT NOT NULL,
                    num_opponents INTEGER NOT NULL DEFAULT 1,
                    win_equity REAL NOT NULL DEFAULT 0.0,
                    hand_summary TEXT NOT NULL DEFAULT '',
                    probabilities_json TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT ''
                )
                """
            )

    def add_entry(
        self,
        analysis: Dict,
        source: str = "manual",
        notes: str = "",
    ) -> Dict:
        created_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        hole_codes = [c["code"] for c in analysis.get("hole_cards", [])]
        board_codes = [c["code"] for c in analysis.get("board_cards", [])]
        equity_info = analysis.get("equity", {})
        current_hand = analysis.get("current_hand") or {}
        summary = current_hand.get("description") or analysis.get("street", "Hand")
        probs = [
            {
                "hand": p["hand"],
                "exact_prob": round(p["exact_prob"], 6),
                "at_least_prob": round(p["at_least_prob"], 6),
            }
            for p in analysis.get("probabilities", [])
        ]

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO hand_logs (
                    created_at, source, street, hole_cards_json, board_cards_json,
                    num_opponents, win_equity, hand_summary, probabilities_json, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    source,
                    analysis.get("street", "Unknown"),
                    json.dumps(hole_codes),
                    json.dumps(board_codes),
                    int(equity_info.get("num_opponents", 1)),
                    float(equity_info.get("equity", 0.0)),
                    summary,
                    json.dumps(probs),
                    notes,
                ),
            )
            entry_id = cur.lastrowid

        return self.get_entry(int(entry_id))

    def get_entry(self, entry_id: int) -> Dict:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM hand_logs WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            raise KeyError(f"Hand log {entry_id} not found")
        return self._row_to_dict(row)

    def list_entries(self, limit: int = 50) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM hand_logs ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def delete_entry(self, entry_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM hand_logs WHERE id = ?", (entry_id,))
            return cur.rowcount > 0

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM hand_logs")

    def export_text(self, limit: int = 100) -> str:
        """Human-readable text report (honoring the original `hand_logs.txt` export idea)."""
        entries = self.list_entries(limit=limit)
        if not entries:
            return "No hands logged yet.\n"
        lines = ["=== Texas Hold'em Unified Hand History ===", ""]
        for e in entries:
            hole_str = " ".join(e["hole_cards"]) or "(none)"
            board_str = " ".join(e["board_cards"]) or "(none)"
            lines.append(
                f"[#{e['id']}] {e['created_at']} | Source: {e['source']} | Street: {e['street']}"
            )
            lines.append(
                f"  Pocket: {hole_str} | Board: {board_str} | Opponents: {e['num_opponents']}"
            )
            lines.append(
                f"  Hand: {e['hand_summary']} | Equity: {e['win_equity'] * 100:.2f}%"
            )
            if e["notes"]:
                lines.append(f"  Notes: {e['notes']}")
            lines.append("  Probabilities (Exact / At Least):")
            for p in e["probabilities"]:
                lines.append(
                    f"    - {p['hand']:<16}: {p['exact_prob'] * 100:6.2f}%  (>= {p['at_least_prob'] * 100:6.2f}%)"
                )
            lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict:
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "source": row["source"],
            "street": row["street"],
            "hole_cards": json.loads(row["hole_cards_json"]),
            "board_cards": json.loads(row["board_cards_json"]),
            "num_opponents": row["num_opponents"],
            "win_equity": row["win_equity"],
            "hand_summary": row["hand_summary"],
            "probabilities": json.loads(row["probabilities_json"]),
            "notes": row["notes"],
        }
