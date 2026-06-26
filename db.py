import sqlite3
import os
from contextlib import contextmanager


class Database:
    TABLE_MAP = {
        'indexes': 'important_indexes',
        'sectors': 'important_sectors',
        'stocks': 'important_stocks',
    }

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._mem_conn = None  # cached connection for :memory: databases

    @contextmanager
    def _connect(self):
        if self.db_path == ':memory:':
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(':memory:')
                self._mem_conn.row_factory = sqlite3.Row
                self._mem_conn.execute("PRAGMA foreign_keys=ON")
            yield self._mem_conn
        else:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA foreign_keys=ON")
                yield conn
            finally:
                conn.close()

    def _execute(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._connect() as conn:
            cur = conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

    def _execute_write(self, sql: str, params: tuple = ()) -> int:
        with self._connect() as conn:
            cur = conn.execute(sql, params)
            conn.commit()
            return cur.rowcount

    def _executemany_write(self, sql: str, rows: list[tuple]) -> int:
        with self._connect() as conn:
            cur = conn.executemany(sql, rows)
            conn.commit()
            return len(rows)

    def init_tables(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS important_indexes (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS important_sectors (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS important_stocks (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daily_kline (
                    trade_date TEXT NOT NULL,
                    code       TEXT NOT NULL,
                    name       TEXT NOT NULL,
                    open       REAL,
                    high       REAL,
                    low        REAL,
                    close      REAL,
                    volume     REAL,
                    PRIMARY KEY (trade_date, code)
                );
                CREATE TABLE IF NOT EXISTS min5_kline (
                    trade_time TEXT NOT NULL,
                    code       TEXT NOT NULL,
                    name       TEXT NOT NULL,
                    open       REAL,
                    high       REAL,
                    low        REAL,
                    close      REAL,
                    volume     REAL,
                    PRIMARY KEY (trade_time, code)
                );

                CREATE TABLE IF NOT EXISTS agent_configs (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    name        TEXT NOT NULL,
                    style_hint  TEXT NOT NULL,
                    enabled     INTEGER NOT NULL DEFAULT 1,
                    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
                );
                CREATE TABLE IF NOT EXISTS agent_accounts (
                    agent_id    INTEGER PRIMARY KEY,
                    total_asset REAL NOT NULL DEFAULT 1000000.00,
                    cash        REAL NOT NULL DEFAULT 1000000.00,
                    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
                    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
                );
                CREATE TABLE IF NOT EXISTS agent_positions (
                    agent_id      INTEGER NOT NULL,
                    code          TEXT NOT NULL,
                    name          TEXT NOT NULL,
                    quantity      INTEGER NOT NULL,
                    avg_cost      REAL NOT NULL,
                    current_price REAL NOT NULL DEFAULT 0,
                    market_value  REAL GENERATED ALWAYS AS (quantity * current_price) STORED,
                    updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
                    PRIMARY KEY (agent_id, code),
                    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
                );
                CREATE TABLE IF NOT EXISTS trade_records (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent_id    INTEGER NOT NULL,
                    code        TEXT NOT NULL,
                    name        TEXT NOT NULL,
                    direction   TEXT NOT NULL,
                    price       REAL NOT NULL,
                    quantity    INTEGER NOT NULL,
                    amount      REAL NOT NULL,
                    trade_time  TEXT NOT NULL,
                    reason      TEXT NOT NULL,
                    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
                );
                CREATE TABLE IF NOT EXISTS daily_summaries (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent_id     INTEGER NOT NULL,
                    summary_date TEXT NOT NULL,
                    content      TEXT NOT NULL,
                    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
                    UNIQUE(agent_id, summary_date),
                    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
                );
                CREATE TABLE IF NOT EXISTS agent_chat (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent_id    INTEGER NOT NULL,
                    role        TEXT NOT NULL,
                    content     TEXT NOT NULL,
                    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
                    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
                );
            """)
            conn.commit()

    # ── Code management ──────────────────────────────────────────

    def add_code(self, table: str, code: str, name: str):
        if table not in self.TABLE_MAP:
            raise ValueError(f"Invalid table: {table}")
        tbl = self.TABLE_MAP[table]
        self._execute_write(
            f"INSERT OR REPLACE INTO {tbl} (code, name) VALUES (?, ?)",
            (code, name)
        )

    def delete_code(self, table: str, code: str):
        if table not in self.TABLE_MAP:
            raise ValueError(f"Invalid table: {table}")
        tbl = self.TABLE_MAP[table]
        self._execute_write(f"DELETE FROM {tbl} WHERE code = ?", (code,))

    def update_name(self, table: str, code: str, new_name: str):
        if table not in self.TABLE_MAP:
            raise ValueError(f"Invalid table: {table}")
        tbl = self.TABLE_MAP[table]
        self._execute_write(
            f"UPDATE {tbl} SET name = ? WHERE code = ?", (new_name, code)
        )
        self._execute_write(
            "UPDATE daily_kline SET name = ? WHERE code = ?", (new_name, code)
        )
        self._execute_write(
            "UPDATE min5_kline SET name = ? WHERE code = ?", (new_name, code)
        )

    def get_codes(self, table: str) -> list[dict]:
        if table not in self.TABLE_MAP:
            raise ValueError(f"Invalid table: {table}")
        tbl = self.TABLE_MAP[table]
        return self._execute(f"SELECT code, name FROM {tbl} ORDER BY code")

    def get_all_codes(self) -> list[dict]:
        result = []
        for key, tbl in self.TABLE_MAP.items():
            rows = self._execute(f"SELECT code, name FROM {tbl} ORDER BY code")
            for r in rows:
                r['source'] = key
                result.append(r)
        return result

    # ── K-line operations ────────────────────────────────────────

    def insert_daily_klines(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        sql = """INSERT OR REPLACE INTO daily_kline
                 (trade_date, code, name, open, high, low, close, volume)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""
        tuples = [
            (r['trade_date'], r['code'], r['name'],
             r['open'], r['high'], r['low'], r['close'], r['volume'])
            for r in rows
        ]
        return self._executemany_write(sql, tuples)

    def insert_min5_klines(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        sql = """INSERT OR REPLACE INTO min5_kline
                 (trade_time, code, name, open, high, low, close, volume)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""
        tuples = [
            (r['trade_time'], r['code'], r['name'],
             r['open'], r['high'], r['low'], r['close'], r['volume'])
            for r in rows
        ]
        return self._executemany_write(sql, tuples)

    def get_existing_daily_dates(self, code: str) -> set[str]:
        rows = self._execute(
            "SELECT trade_date FROM daily_kline WHERE code = ?", (code,)
        )
        return {r['trade_date'] for r in rows}

    def get_daily_klines(self, code: str, limit: int = 100) -> list[dict]:
        rows = self._execute(
            "SELECT * FROM daily_kline WHERE code = ? ORDER BY trade_date DESC LIMIT ?",
            (code, limit)
        )
        return rows[::-1]  # oldest-first for ECharts candlestick rendering

    def get_min5_klines(self, code: str, limit: int = 100) -> list[dict]:
        rows = self._execute(
            "SELECT * FROM min5_kline WHERE code = ? ORDER BY trade_time DESC LIMIT ?",
            (code, limit)
        )
        return rows[::-1]  # oldest-first for ECharts candlestick rendering

    # ── Stats ────────────────────────────────────────────────────

    def get_code_counts(self) -> dict:
        result = {}
        for key, tbl in self.TABLE_MAP.items():
            rows = self._execute(f"SELECT COUNT(*) as cnt FROM {tbl}")
            result[key] = rows[0]['cnt']
        return result

    def get_db_file_size(self) -> str:
        if self.db_path == ':memory:':
            return 'N/A (memory)'
        size_bytes = os.path.getsize(self.db_path)
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        else:
            return f"{size_bytes / (1024 * 1024):.1f} MB"

    def get_latest_sync_times(self) -> dict:
        daily = self._execute("SELECT MAX(trade_date) as d FROM daily_kline")
        min5 = self._execute("SELECT MAX(trade_time) as d FROM min5_kline")
        return {
            'latest_daily': daily[0]['d'] if daily else None,
            'latest_min5': min5[0]['d'] if min5 else None,
        }
