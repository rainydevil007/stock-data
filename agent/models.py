"""Database operations for agent-related tables."""

from datetime import date
from db import Database


class AgentModels:
    """Reuses Database's internal _execute / _execute_write methods."""

    def __init__(self, db: Database):
        self._db = db

    # ── Agent Config ────────────────────────────────────────────

    def add_agent(self, name: str, style_hint: str) -> int:
        self._db._execute_write(
            "INSERT INTO agent_configs (name, style_hint) VALUES (?, ?)",
            (name, style_hint),
        )
        rows = self._db._execute(
            "SELECT id FROM agent_configs ORDER BY id DESC LIMIT 1"
        )
        agent_id = rows[0]["id"]
        self._db._execute_write(
            "INSERT INTO agent_accounts (agent_id, total_asset, cash) VALUES (?, 1000000.00, 1000000.00)",
            (agent_id,),
        )
        return agent_id

    def delete_agent(self, agent_id: int):
        self._db._execute_write("DELETE FROM agent_chat WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM daily_summaries WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM trade_records WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM agent_positions WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM agent_accounts WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM agent_configs WHERE id = ?", (agent_id,))

    def get_agent(self, agent_id: int) -> dict | None:
        rows = self._db._execute(
            "SELECT * FROM agent_configs WHERE id = ?", (agent_id,)
        )
        return rows[0] if rows else None

    def list_agents(self) -> list[dict]:
        return self._db._execute(
            """SELECT c.*, a.total_asset, a.cash
               FROM agent_configs c
               LEFT JOIN agent_accounts a ON a.agent_id = c.id
               ORDER BY c.id"""
        )

    def update_style_hint(self, agent_id: int, style_hint: str):
        self._db._execute_write(
            "UPDATE agent_configs SET style_hint = ?, updated_at = datetime('now') WHERE id = ?",
            (style_hint, agent_id),
        )

    def set_enabled(self, agent_id: int, enabled: bool):
        self._db._execute_write(
            "UPDATE agent_configs SET enabled = ? WHERE id = ?",
            (1 if enabled else 0, agent_id),
        )

    # ── Account ─────────────────────────────────────────────────

    def get_account(self, agent_id: int) -> dict | None:
        rows = self._db._execute(
            "SELECT * FROM agent_accounts WHERE agent_id = ?", (agent_id,)
        )
        return rows[0] if rows else None

    def update_account(self, agent_id: int, total_asset: float, cash: float):
        self._db._execute_write(
            """UPDATE agent_accounts
               SET total_asset = ?, cash = ?, updated_at = datetime('now')
               WHERE agent_id = ?""",
            (total_asset, cash, agent_id),
        )

    # ── Positions ───────────────────────────────────────────────

    def get_positions(self, agent_id: int) -> list[dict]:
        return self._db._execute(
            "SELECT * FROM agent_positions WHERE agent_id = ? ORDER BY code",
            (agent_id,),
        )

    def get_position(self, agent_id: int, code: str) -> dict | None:
        rows = self._db._execute(
            "SELECT * FROM agent_positions WHERE agent_id = ? AND code = ?",
            (agent_id, code),
        )
        return rows[0] if rows else None

    def upsert_position(self, agent_id: int, code: str, name: str,
                        quantity: int, avg_cost: float, current_price: float):
        self._db._execute_write(
            """INSERT OR REPLACE INTO agent_positions
               (agent_id, code, name, quantity, avg_cost, current_price, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, datetime('now'))""",
            (agent_id, code, name, quantity, avg_cost, current_price),
        )

    def delete_position(self, agent_id: int, code: str):
        self._db._execute_write(
            "DELETE FROM agent_positions WHERE agent_id = ? AND code = ?",
            (agent_id, code),
        )

    # ── Trade Records ───────────────────────────────────────────

    def add_trade(self, agent_id: int, code: str, name: str,
                  direction: str, price: float, quantity: int,
                  amount: float, reason: str):
        self._db._execute_write(
            """INSERT INTO trade_records
               (agent_id, code, name, direction, price, quantity, amount, trade_time, reason)
               VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), ?)""",
            (agent_id, code, name, direction, price, quantity, amount, reason),
        )

    def get_trades(self, agent_id: int, limit: int = 50, offset: int = 0) -> list[dict]:
        return self._db._execute(
            """SELECT * FROM trade_records
               WHERE agent_id = ?
               ORDER BY trade_time DESC
               LIMIT ? OFFSET ?""",
            (agent_id, limit, offset),
        )

    def get_trades_today(self, agent_id: int) -> list[dict]:
        today = date.today().isoformat()
        return self._db._execute(
            """SELECT * FROM trade_records
               WHERE agent_id = ? AND trade_time >= ?
               ORDER BY trade_time DESC""",
            (agent_id, today),
        )

    # ── Daily Summaries ─────────────────────────────────────────

    def save_summary(self, agent_id: int, summary_date: str, content: str):
        self._db._execute_write(
            """INSERT OR REPLACE INTO daily_summaries
               (agent_id, summary_date, content)
               VALUES (?, ?, ?)""",
            (agent_id, summary_date, content),
        )

    def get_summaries(self, agent_id: int, limit: int = 20) -> list[dict]:
        return self._db._execute(
            """SELECT * FROM daily_summaries
               WHERE agent_id = ?
               ORDER BY summary_date DESC
               LIMIT ?""",
            (agent_id, limit),
        )

    # ── Chat ────────────────────────────────────────────────────

    def add_chat(self, agent_id: int, role: str, content: str):
        self._db._execute_write(
            "INSERT INTO agent_chat (agent_id, role, content) VALUES (?, ?, ?)",
            (agent_id, role, content),
        )

    def get_chats(self, agent_id: int, limit: int = 50) -> list[dict]:
        return self._db._execute(
            """SELECT * FROM agent_chat
               WHERE agent_id = ?
               ORDER BY id DESC
               LIMIT ?""",
            (agent_id, limit),
        )

    def get_recent_user_chats(self, agent_id: int, limit: int = 5) -> list[dict]:
        """Get the most recent N user messages (for prompt injection)."""
        return self._db._execute(
            """SELECT * FROM agent_chat
               WHERE agent_id = ? AND role = 'user'
               ORDER BY id DESC
               LIMIT ?""",
            (agent_id, limit),
        )
