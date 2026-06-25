# 股票数据维护系统 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local stock data maintenance system with Web UI for managing watchlists (indexes, sectors, stocks) and auto-syncing daily and 5-minute K-line data via TDX interface.

**Architecture:** Flask web app with SQLite backend, pytdx for TDX data interface, APScheduler for scheduled data sync. Server-side rendered templates with htmx for interactivity and ECharts for K-line charts.

**Tech Stack:** Python 3.10+, Flask, SQLite, pytdx, APScheduler, exchange_calendars, htmx 2.x, ECharts 5.x, PyYAML

## Global Constraints

- Single user, local deployment only
- SQLite as the sole database (no external DB service)
- pytdx for all TDX data access (local file parsing + TCP)
- Config via config.yaml, no .env files
- Web UI in Chinese (Simplified)
- htmx CDN (unpkg.com/htmx.org@2.0.4), ECharts CDN (cdn.jsdelivr.net/npm/echarts@5.6.0)

---

## File Structure

```
stockdata/
├── run.py                  # Entry point: creates DB, starts scheduler + Flask
├── app.py                  # Flask app factory + all routes
├── db.py                   # Database class (code CRUD, kline I/O, stats)
├── tdx.py                  # TDX data fetchers + retry + exceptions
├── scheduler.py            # APScheduler setup + trading-day logic
├── config.yaml             # User-editable configuration
├── requirements.txt        # Python dependencies
├── stockdata.db            # SQLite database (auto-generated at runtime)
├── tests/
│   ├── __init__.py
│   ├── conftest.py         # Fixtures: in-memory DB, test app client
│   ├── test_db.py
│   ├── test_tdx.py
│   ├── test_scheduler.py
│   └── test_app.py
├── templates/
│   ├── base.html           # Base layout with nav + htmx
│   ├── dashboard.html      # System status dashboard
│   ├── index_list.html     # Reusable template for index/sector/stock mgmt
│   └── data_view.html      # K-line chart + data table
└── static/
    └── style.css           # Minimal styling
```

---

### Task 1: Project Scaffolding & Configuration

**Files:**
- Create: `requirements.txt`
- Create: `config.yaml`
- Create: `tests/__init__.py` (empty)
- Create: `tests/conftest.py`

**Interfaces:**
- Consumes: (none — this is the first task)
- Produces: `config.yaml` consumed by all downstream tasks; `conftest.py` fixtures consumed by all test modules

- [ ] **Step 1: Write requirements.txt**

```
flask>=3.0
pytdx>=1.72
apscheduler>=3.10
exchange_calendars>=4.5
pyyaml>=6.0
pytest>=8.0
```

- [ ] **Step 2: Write config.yaml**

```yaml
tdx:
  data_path: "C:\\zd_zsone\\T0002\\export"
  tcp_host: "127.0.0.1"
  tcp_port: 7709
  timeout: 10

database:
  path: "stockdata.db"

scheduler:
  daily_sync_time: "16:00"
  min5_start: "09:25"
  min5_end: "15:05"
  min5_interval: 5

retry:
  max_attempts: 3
  intervals: [3, 10, 30]
```

- [ ] **Step 3: Write tests/__init__.py**

```python
```

- [ ] **Step 4: Write tests/conftest.py**

```python
import pytest
import sqlite3
import tempfile
import os


@pytest.fixture
def db_path():
    """Temporary database file path."""
    fd, path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    yield path
    os.unlink(path)


@pytest.fixture
def db(db_path):
    """Database instance with initialized tables."""
    from db import Database
    database = Database(db_path)
    database.init_tables()
    return database


@pytest.fixture
def test_config():
    """Minimal config dict for testing."""
    return {
        'tdx': {
            'data_path': 'C:\\test\\tdx\\export',
            'tcp_host': '127.0.0.1',
            'tcp_port': 7709,
            'timeout': 5,
        },
        'database': {'path': ':memory:'},
        'scheduler': {
            'daily_sync_time': '16:00',
            'min5_start': '09:25',
            'min5_end': '15:05',
            'min5_interval': 5,
        },
        'retry': {
            'max_attempts': 3,
            'intervals': [1, 2, 3],
        },
    }
```

- [ ] **Step 5: Verify pyyaml is installed and config parses**

Run: `python -c "import yaml; c = yaml.safe_load(open('config.yaml', encoding='utf-8')); print(c['tdx']['tcp_host'])"`
Expected: `127.0.0.1`

- [ ] **Step 6: Commit**

```bash
git add requirements.txt config.yaml tests/
git commit -m "feat: add project scaffolding and configuration"
```

---

### Task 2: Database Module

**Files:**
- Create: `db.py`
- Create: `tests/test_db.py`

**Interfaces:**
- Consumes: `config.yaml` database.path (passed via constructor)
- Produces: `Database` class with all methods listed below

```python
class Database:
    TABLE_MAP = {
        'indexes': 'important_indexes',
        'sectors': 'important_sectors',
        'stocks': 'important_stocks',
    }

    def __init__(self, db_path: str) -> None
    def init_tables(self) -> None
    def add_code(self, table: str, code: str, name: str) -> None
    def delete_code(self, table: str, code: str) -> None
    def update_name(self, table: str, code: str, new_name: str) -> None
    def get_codes(self, table: str) -> list[dict]
    def get_all_codes(self) -> list[dict]
    def insert_daily_klines(self, rows: list[dict]) -> int
    def insert_min5_klines(self, rows: list[dict]) -> int
    def get_existing_daily_dates(self, code: str) -> set[str]
    def get_daily_klines(self, code: str, limit: int = 100) -> list[dict]
    def get_min5_klines(self, code: str, limit: int = 100) -> list[dict]
    def get_code_counts(self) -> dict
    def get_db_file_size(self) -> str
    def get_latest_sync_times(self) -> dict
```

- [ ] **Step 1: Write failing tests in tests/test_db.py**

```python
import pytest


class TestDatabaseInit:
    def test_init_tables_creates_all_five_tables(self, db):
        tables = db._execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        table_names = [t['name'] for t in tables]
        assert 'important_indexes' in table_names
        assert 'important_sectors' in table_names
        assert 'important_stocks' in table_names
        assert 'daily_kline' in table_names
        assert 'min5_kline' in table_names

    def test_init_tables_is_idempotent(self, db):
        db.init_tables()  # second call should not raise


class TestCodeManagement:
    def test_add_and_get_code(self, db):
        db.add_code('indexes', '000001', '上证指数')
        codes = db.get_codes('indexes')
        assert len(codes) == 1
        assert codes[0]['code'] == '000001'
        assert codes[0]['name'] == '上证指数'

    def test_add_duplicate_code_replaces_name(self, db):
        db.add_code('indexes', '000001', '上证指数')
        db.add_code('indexes', '000001', '上证综合指数')
        codes = db.get_codes('indexes')
        assert len(codes) == 1
        assert codes[0]['name'] == '上证综合指数'

    def test_delete_code(self, db):
        db.add_code('stocks', '600036', '招商银行')
        db.delete_code('stocks', '600036')
        assert len(db.get_codes('stocks')) == 0

    def test_delete_nonexistent_code_does_not_raise(self, db):
        db.delete_code('stocks', '999999')  # should not raise

    def test_update_name_cascades_to_daily_kline(self, db):
        db.add_code('stocks', '000001', '平安银行')
        db.insert_daily_klines([{
            'trade_date': '2026-06-01', 'code': '000001', 'name': '平安银行',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
        }])
        db.update_name('stocks', '000001', '平安银行(新)')
        klines = db.get_daily_klines('000001')
        assert klines[0]['name'] == '平安银行(新)'
        codes = db.get_codes('stocks')
        assert codes[0]['name'] == '平安银行(新)'

    def test_update_name_cascades_to_min5_kline(self, db):
        db.add_code('stocks', '000001', '平安银行')
        db.insert_min5_klines([{
            'trade_time': '2026-06-01 09:35:00', 'code': '000001', 'name': '平安银行',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e5
        }])
        db.update_name('stocks', '000001', '平安银行(新)')
        klines = db.get_min5_klines('000001')
        assert klines[0]['name'] == '平安银行(新)'

    def test_invalid_table_raises_value_error(self, db):
        with pytest.raises(ValueError):
            db.add_code('bogus', '000001', 'test')


class TestGetAllCodes:
    def test_returns_codes_from_all_tables_with_type(self, db):
        db.add_code('indexes', '000001', '上证指数')
        db.add_code('sectors', '880401', '医药')
        db.add_code('stocks', '600036', '招商银行')
        all_codes = db.get_all_codes()
        assert len(all_codes) == 3
        types = {c['source'] for c in all_codes}
        assert types == {'indexes', 'sectors', 'stocks'}


class TestKlineOperations:
    def test_insert_and_get_daily_klines(self, db):
        rows = [
            {'trade_date': '2026-06-01', 'code': '000001', 'name': '测试',
             'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6},
            {'trade_date': '2026-06-02', 'code': '000001', 'name': '测试',
             'open': 10.5, 'high': 12.0, 'low': 10.0, 'close': 11.5, 'volume': 2e6},
        ]
        inserted = db.insert_daily_klines(rows)
        assert inserted == 2
        result = db.get_daily_klines('000001', limit=100)
        assert len(result) == 2
        assert result[0]['trade_date'] == '2026-06-02'  # newest first

    def test_insert_daily_klines_replace_on_conflict(self, db):
        db.insert_daily_klines([{
            'trade_date': '2026-06-01', 'code': '000001', 'name': '测试',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
        }])
        db.insert_daily_klines([{
            'trade_date': '2026-06-01', 'code': '000001', 'name': '测试',
            'open': 9.0, 'high': 12.0, 'low': 8.5, 'close': 11.5, 'volume': 3e6
        }])
        result = db.get_daily_klines('000001')
        assert len(result) == 1
        assert result[0]['close'] == 11.5

    def test_insert_and_get_min5_klines(self, db):
        rows = [{
            'trade_time': '2026-06-01 09:35:00', 'code': '000001', 'name': '测试',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e5
        }]
        inserted = db.insert_min5_klines(rows)
        assert inserted == 1
        result = db.get_min5_klines('000001', limit=100)
        assert len(result) == 1

    def test_get_daily_klines_respects_limit(self, db):
        for i in range(10):
            db.insert_daily_klines([{
                'trade_date': f'2026-06-{i+1:02d}', 'code': '000001', 'name': '测试',
                'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
            }])
        result = db.get_daily_klines('000001', limit=5)
        assert len(result) == 5

    def test_get_existing_daily_dates(self, db):
        db.insert_daily_klines([
            {'trade_date': '2026-06-01', 'code': '000001', 'name': '测试',
             'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6},
        ])
        dates = db.get_existing_daily_dates('000001')
        assert '2026-06-01' in dates
        assert '2026-06-02' not in dates

    def test_insert_empty_rows_returns_zero(self, db):
        assert db.insert_daily_klines([]) == 0
        assert db.insert_min5_klines([]) == 0


class TestStats:
    def test_get_code_counts(self, db):
        db.add_code('indexes', '000001', '上证指数')
        db.add_code('indexes', '399001', '深证成指')
        db.add_code('stocks', '600036', '招商银行')
        counts = db.get_code_counts()
        assert counts == {'indexes': 2, 'sectors': 0, 'stocks': 1}

    def test_get_latest_sync_times_empty(self, db):
        times = db.get_latest_sync_times()
        assert times['latest_daily'] is None
        assert times['latest_min5'] is None

    def test_get_latest_sync_times_with_data(self, db):
        db.insert_daily_klines([{
            'trade_date': '2026-06-20', 'code': '000001', 'name': '测试',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
        }])
        db.insert_min5_klines([{
            'trade_time': '2026-06-20 14:55:00', 'code': '000001', 'name': '测试',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e5
        }])
        times = db.get_latest_sync_times()
        assert times['latest_daily'] == '2026-06-20'
        assert times['latest_min5'] == '2026-06-20 14:55:00'

    def test_get_db_file_size(self, db):
        size = db.get_db_file_size()
        assert size is not None
        assert 'KB' in size or 'MB' in size or 'B' in size
```

- [ ] **Step 2: Run tests to verify they all fail**

Run: `pytest tests/test_db.py -v`
Expected: all tests fail with `ModuleNotFoundError: No module named 'db'`

- [ ] **Step 3: Write db.py**

```python
import sqlite3
import os


class Database:
    TABLE_MAP = {
        'indexes': 'important_indexes',
        'sectors': 'important_sectors',
        'stocks': 'important_stocks',
    }

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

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
            return cur.rowcount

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
        return self._execute(
            "SELECT * FROM daily_kline WHERE code = ? ORDER BY trade_date DESC LIMIT ?",
            (code, limit)
        )[::-1]  # return oldest first for chart display

    def get_min5_klines(self, code: str, limit: int = 100) -> list[dict]:
        return self._execute(
            "SELECT * FROM min5_kline WHERE code = ? ORDER BY trade_time DESC LIMIT ?",
            (code, limit)
        )[::-1]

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
```

- [ ] **Step 4: Run tests to verify they all pass**

Run: `pytest tests/test_db.py -v`
Expected: all 17 tests pass

- [ ] **Step 5: Commit**

```bash
git add db.py tests/test_db.py
git commit -m "feat: add database module with code CRUD and kline operations"
```

---

### Task 3: TDX Data Interface

**Files:**
- Create: `tdx.py`
- Create: `tests/test_tdx.py`

**Interfaces:**
- Consumes: `config.yaml` tdx section values (passed as function args)
- Produces: `fetch_daily_kline()`, `fetch_min5_kline()`, `check_tdx_available()`, `TDXConnectionError`, `TDXDataError`

```python
class TDXConnectionError(Exception): ...
class TDXDataError(Exception): ...

def fetch_daily_kline(code: str, data_path: str, count: int = 200) -> list[dict]
def fetch_min5_kline(code: str, host: str, port: int, count: int = 200) -> list[dict]
def check_tdx_available(host: str, port: int, timeout: int = 5) -> bool
```

- [ ] **Step 1: Write failing tests in tests/test_tdx.py**

```python
import pytest
from unittest.mock import patch, MagicMock


class TestFetchDailyKline:
    def test_returns_formatted_kline_list(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20', '2026-06-19'],
            'open': [10.0, 9.5],
            'close': [10.5, 9.8],
            'high': [11.0, 10.0],
            'low': [9.5, 9.0],
            'volume': [1e6, 2e6],
        })

        with patch('tdx.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df.return_value = mock_df
            from tdx import fetch_daily_kline
            result = fetch_daily_kline('sz000001', 'C:\\tdx\\export', 200)

        assert len(result) == 2
        assert result[0] == {
            'trade_date': '2026-06-20', 'code': '000001', 'name': '000001',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
        }

    def test_determines_prefix_sh_for_shanghai_codes(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20'],
            'open': [10.0], 'close': [10.5], 'high': [11.0], 'low': [9.5],
            'volume': [1e6],
        })

        with patch('tdx.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df.return_value = mock_df
            from tdx import fetch_daily_kline
            fetch_daily_kline('600036', 'C:\\tdx\\export')

            called_path = MockReader.return_value.get_df.call_args[0][0]
            assert called_path == 'C:\\tdx\\export\\sh600036.day'

    def test_determines_prefix_sz_for_shenzhen_codes(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20'],
            'open': [10.0], 'close': [10.5], 'high': [11.0], 'low': [9.5],
            'volume': [1e6],
        })

        with patch('tdx.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df.return_value = mock_df
            from tdx import fetch_daily_kline
            fetch_daily_kline('000001', 'C:\\tdx\\export')

            called_path = MockReader.return_value.get_df.call_args[0][0]
            assert called_path == 'C:\\tdx\\export\\sz000001.day'

    def test_raises_tdx_data_error_on_file_not_found(self):
        with patch('tdx.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df.side_effect = FileNotFoundError()
            from tdx import fetch_daily_kline, TDXDataError
            with pytest.raises(TDXDataError):
                fetch_daily_kline('000001', 'C:\\tdx\\export')


class TestFetchMin5Kline:
    def test_returns_formatted_kline_list(self):
        mock_api = MagicMock()
        mock_api.get_security_bars.return_value = [
            (20260620, 103500, 10.0, 10.5, 11.0, 9.5, 100000.0, 0.0),
            (20260620, 104000, 10.5, 10.8, 11.5, 10.0, 200000.0, 0.0),
        ]

        with patch('tdx.TdxHq_API') as MockAPI:
            MockAPI.return_value.__enter__.return_value = mock_api
            MockAPI.return_value.__exit__.return_value = False
            from tdx import fetch_min5_kline
            result = fetch_min5_kline('000001', '127.0.0.1', 7709, 200)

        assert len(result) == 2
        assert result[0]['code'] == '000001'
        assert result[0]['open'] == 10.0
        assert '09:35' in result[0]['trade_time']  # 103500 = 10:35:00

    def test_raises_tdx_connection_error_on_failure(self):
        with patch('tdx.TdxHq_API') as MockAPI:
            MockAPI.return_value.__enter__.side_effect = ConnectionRefusedError()
            from tdx import fetch_min5_kline, TDXConnectionError
            with pytest.raises(TDXConnectionError):
                fetch_min5_kline('000001', '127.0.0.1', 7709)


class TestCheckTdxAvailable:
    def test_returns_true_when_connected(self):
        mock_api = MagicMock()
        mock_api.connect.return_value = True

        with patch('tdx.TdxHq_API', return_value=mock_api):
            from tdx import check_tdx_available
            assert check_tdx_available('127.0.0.1', 7709)

    def test_returns_false_when_connection_fails(self):
        mock_api = MagicMock()
        mock_api.connect.side_effect = ConnectionRefusedError()

        with patch('tdx.TdxHq_API', return_value=mock_api):
            from tdx import check_tdx_available
            assert not check_tdx_available('127.0.0.1', 7709)
```

- [ ] **Step 2: Run tests to verify they all fail**

Run: `pytest tests/test_tdx.py -v`
Expected: all tests fail with `ModuleNotFoundError: No module named 'tdx'`

- [ ] **Step 3: Write tdx.py**

```python
import time
from datetime import datetime

from pytdx.hq import TdxHq_API
from pytdx.reader import TdxDailyBarReader


class TDXConnectionError(Exception):
    """Raised when TDX TCP connection fails."""


class TDXDataError(Exception):
    """Raised when TDX data cannot be parsed or file not found."""


def _get_market(code: str) -> int:
    """0 = Shanghai, 1 = Shenzhen."""
    if code.startswith(('6', '68', '9')):
        return 0
    return 1


def _get_file_prefix(code: str) -> str:
    return 'sh' if _get_market(code) == 0 else 'sz'


def _retry(fn, max_attempts: int, intervals: list[int]):
    last_exc = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except (TDXConnectionError, TDXDataError):
            raise
        except Exception as e:
            last_exc = e
            if attempt < max_attempts - 1:
                wait = intervals[min(attempt, len(intervals) - 1)]
                time.sleep(wait)
    raise TDXConnectionError(f"Failed after {max_attempts} attempts: {last_exc}")


def fetch_daily_kline(code: str, data_path: str, count: int = 200,
                      max_attempts: int = 3, intervals: list[int] = None) -> list[dict]:
    if intervals is None:
        intervals = [3, 10, 30]

    def _fetch():
        reader = TdxDailyBarReader()
        prefix = _get_file_prefix(code)
        file_path = f"{data_path}\\{prefix}{code}.day"
        try:
            df = reader.get_df(file_path)
        except FileNotFoundError:
            raise TDXDataError(f"Daily data file not found: {file_path}")

        if df.empty:
            return []

        recent = df.tail(count)
        results = []
        for _, row in recent.iterrows():
            results.append({
                'trade_date': str(row['date'])[:10],
                'code': code,
                'name': code,
                'open': float(row['open']),
                'high': float(row['high']),
                'low': float(row['low']),
                'close': float(row['close']),
                'volume': float(row['volume']),
            })
        return results

    return _retry(_fetch, max_attempts, intervals)


def _format_min5_time(date_int: int, time_int: int) -> str:
    """Convert TDX int date/time to 'YYYY-MM-DD HH:MM:SS' string."""
    date_str = str(date_int)
    time_str = str(time_int).zfill(6)
    return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]} {time_str[:2]}:{time_str[2:4]}:{time_str[4:6]}"


def fetch_min5_kline(code: str, host: str, port: int, count: int = 200,
                     max_attempts: int = 3, intervals: list[int] = None) -> list[dict]:
    if intervals is None:
        intervals = [3, 10, 30]

    def _fetch():
        market = _get_market(code)
        try:
            api = TdxHq_API()
            with api.connect(host, port):
                data = api.get_security_bars(0, market, code, 0, count)
        except Exception as e:
            raise TDXConnectionError(f"Cannot connect to TDX {host}:{port}: {e}")

        if data is None or len(data) == 0:
            return []

        results = []
        for row in data:
            results.append({
                'trade_time': _format_min5_time(row[0], row[1]),
                'code': code,
                'name': code,
                'open': float(row[2]),
                'close': float(row[3]),
                'high': float(row[4]),
                'low': float(row[5]),
                'volume': float(row[6]),
            })
        return results

    return _retry(_fetch, max_attempts, intervals)


def check_tdx_available(host: str, port: int, timeout: int = 5) -> bool:
    try:
        api = TdxHq_API()
        api.connect(host, port, time_out=timeout)
        api.disconnect()
        return True
    except Exception:
        return False
```

- [ ] **Step 4: Run tests to verify they all pass**

Run: `pytest tests/test_tdx.py -v`
Expected: all 7 tests pass

- [ ] **Step 5: Commit**

```bash
git add tdx.py tests/test_tdx.py
git commit -m "feat: add TDX data interface with retry logic"
```

---

### Task 4: Scheduler Module

**Files:**
- Create: `scheduler.py`
- Create: `tests/test_scheduler.py`

**Interfaces:**
- Consumes: `Database` instance, `config` dict
- Produces: `Scheduler` class

```python
class Scheduler:
    def __init__(self, db: Database, config: dict)
    def start(self) -> None
    def stop(self) -> None
    def sync_daily(self) -> None
    def sync_min5(self) -> None
    def is_trading_day(self) -> bool
    def get_failure_counts(self) -> dict[str, int]
    def get_status(self) -> dict
```

- [ ] **Step 1: Write failing tests in tests/test_scheduler.py**

```python
import pytest
from unittest.mock import patch, MagicMock


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.get_all_codes.return_value = [
        {'code': '000001', 'name': '测试指数', 'source': 'indexes'},
        {'code': '600036', 'name': '测试股票', 'source': 'stocks'},
    ]
    db.get_existing_daily_dates.return_value = set()
    return db


@pytest.fixture
def scheduler(mock_db, test_config):
    from scheduler import Scheduler
    return Scheduler(mock_db, test_config)


class TestSchedulerInit:
    def test_stores_db_and_config(self, mock_db, test_config):
        from scheduler import Scheduler
        s = Scheduler(mock_db, test_config)
        assert s.db is mock_db
        assert s.config is test_config
        assert s.failure_counts == {'daily': 0, 'min5': 0}


class TestTradingDay:
    def test_is_trading_day_mocks_calendar(self, mock_db, test_config):
        from scheduler import Scheduler
        s = Scheduler(mock_db, test_config)
        with patch('scheduler.xcals') as mock_xcals:
            mock_cal = MagicMock()
            mock_cal.is_session.return_value = True
            mock_xcals.get_calendar.return_value = mock_cal

            assert s.is_trading_day() is True
            mock_xcals.get_calendar.assert_called_once_with('XSHG')

    def test_is_trading_day_non_trading(self, mock_db, test_config):
        from scheduler import Scheduler
        s = Scheduler(mock_db, test_config)
        with patch('scheduler.xcals') as mock_xcals:
            mock_cal = MagicMock()
            mock_cal.is_session.return_value = False
            mock_xcals.get_calendar.return_value = mock_cal

            assert s.is_trading_day() is False


class TestSyncDaily:
    def test_sync_daily_skips_non_trading_day(self, scheduler):
        with patch.object(scheduler, 'is_trading_day', return_value=False):
            scheduler.sync_daily()
            scheduler.db.insert_daily_klines.assert_not_called()

    def test_sync_daily_fetches_and_inserts(self, scheduler):
        with patch.object(scheduler, 'is_trading_day', return_value=True):
            with patch('scheduler.fetch_daily_kline') as mock_fetch:
                mock_fetch.return_value = [{
                    'trade_date': '2026-06-20', 'code': '000001', 'name': '测试指数',
                    'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
                }]
                scheduler.sync_daily()

                assert mock_fetch.call_count == 2  # one per code
                scheduler.db.insert_daily_klines.assert_called()

    def test_sync_daily_skips_existing_dates(self, scheduler):
        scheduler.db.get_existing_daily_dates.return_value = {'2026-06-20'}

        with patch.object(scheduler, 'is_trading_day', return_value=True):
            with patch('scheduler.fetch_daily_kline') as mock_fetch:
                mock_fetch.return_value = [{
                    'trade_date': '2026-06-20', 'code': '000001', 'name': '测试指数',
                    'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
                }]
                scheduler.sync_daily()

                # existing dates filtered, nothing to insert
                scheduler.db.insert_daily_klines.assert_not_called()
                # but fetch was still called
                assert mock_fetch.call_count == 2

    def test_sync_daily_counts_failures_per_code(self, scheduler):
        with patch.object(scheduler, 'is_trading_day', return_value=True):
            with patch('scheduler.fetch_daily_kline') as mock_fetch:
                # first code succeeds, second fails
                mock_fetch.side_effect = [
                    [{'trade_date': '2026-06-20', 'code': '000001', 'name': '测试指数',
                      'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6}],
                    Exception("Connection error"),
                ]
                scheduler.sync_daily()

                assert scheduler.failure_counts['daily'] == 1


class TestSyncMin5:
    def test_sync_min5_skips_non_trading_day(self, scheduler):
        with patch.object(scheduler, 'is_trading_day', return_value=False):
            scheduler.sync_min5()
            scheduler.db.insert_min5_klines.assert_not_called()

    def test_sync_min5_skips_outside_time_window(self, scheduler):
        with patch.object(scheduler, 'is_trading_day', return_value=True):
            with patch('scheduler.datetime') as mock_dt:
                mock_dt.now.return_value = mock_dt.replace.return_value
                mock_dt.now.return_value.hour = 20  # after market close
                mock_dt.now.return_value.minute = 0

                scheduler.sync_min5()
                scheduler.db.insert_min5_klines.assert_not_called()

    def test_sync_min5_fetches_and_inserts(self, scheduler):
        with patch.object(scheduler, 'is_trading_day', return_value=True):
            with patch('scheduler.datetime') as mock_dt:
                mock_dt.now.return_value.hour = 10
                mock_dt.now.return_value.minute = 30

                with patch('scheduler.fetch_min5_kline') as mock_fetch:
                    mock_fetch.return_value = [{
                        'trade_time': '2026-06-20 10:30:00', 'code': '000001',
                        'name': '测试指数', 'open': 10.0, 'high': 11.0,
                        'low': 9.5, 'close': 10.5, 'volume': 1e5
                    }]
                    scheduler.sync_min5()

                    scheduler.db.insert_min5_klines.assert_called()


class TestFailureCounts:
    def test_get_failure_counts_returns_copy(self, scheduler):
        scheduler.failure_counts = {'daily': 5, 'min5': 3}
        counts = scheduler.get_failure_counts()
        assert counts == {'daily': 5, 'min5': 3}

    def test_get_status(self, scheduler):
        scheduler.failure_counts = {'daily': 0, 'min5': 2}
        status = scheduler.get_status()
        assert 'failure_counts' in status
        assert status['failure_counts'] == {'daily': 0, 'min5': 2}
```

- [ ] **Step 2: Run tests to verify they all fail**

Run: `pytest tests/test_scheduler.py -v`
Expected: all tests fail with `ModuleNotFoundError`

- [ ] **Step 3: Write scheduler.py**

```python
import logging
from datetime import datetime, time

import exchange_calendars as xcals
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from tdx import fetch_daily_kline, fetch_min5_kline, TDXConnectionError, TDXDataError

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, db, config: dict):
        self.db = db
        self.config = config
        self._scheduler = BackgroundScheduler()
        self.failure_counts = {'daily': 0, 'min5': 0}

    # ── Trading day ──────────────────────────────────────────────

    def is_trading_day(self) -> bool:
        xshg = xcals.get_calendar('XSHG')
        return xshg.is_session(datetime.now().strftime('%Y-%m-%d'))

    def _in_min5_window(self) -> bool:
        now = datetime.now()
        start_h, start_m = 9, 25
        end_h, end_m = 15, 5
        current = time(now.hour, now.minute)
        return time(start_h, start_m) <= current <= time(end_h, end_m)

    # ── Sync logic ───────────────────────────────────────────────

    def sync_daily(self):
        if not self.is_trading_day():
            logger.info("Not a trading day, skipping daily sync")
            return

        logger.info("Starting daily sync")
        codes = self.db.get_all_codes()
        retry_config = self.config['retry']
        total_new = 0

        for item in codes:
            code = item['code']
            try:
                existing_dates = self.db.get_existing_daily_dates(code)
                klines = fetch_daily_kline(
                    code,
                    self.config['tdx']['data_path'],
                    count=5,
                    max_attempts=retry_config['max_attempts'],
                    intervals=retry_config['intervals'],
                )
                new_rows = [k for k in klines if k['trade_date'] not in existing_dates]
                if new_rows:
                    self.db.insert_daily_klines(new_rows)
                    total_new += len(new_rows)
            except (TDXConnectionError, TDXDataError) as e:
                logger.error(f"Daily sync failed for {code}: {e}")
                self.failure_counts['daily'] += 1

        if self.failure_counts['daily'] == 0:
            self.failure_counts['daily'] = 0  # reset on all-success day? keep counting
        logger.info(f"Daily sync complete. New rows: {total_new}")

    def sync_min5(self):
        self.failure_counts['min5'] = 0  # reset each run

        if not self.is_trading_day():
            logger.info("Not a trading day, skipping min5 sync")
            return
        if not self._in_min5_window():
            logger.info("Outside trading hours, skipping min5 sync")
            return

        logger.info("Starting min5 sync")
        codes = self.db.get_all_codes()
        retry_config = self.config['retry']
        total_new = 0

        for item in codes:
            code = item['code']
            try:
                klines = fetch_min5_kline(
                    code,
                    self.config['tdx']['tcp_host'],
                    self.config['tdx']['tcp_port'],
                    count=50,
                    max_attempts=retry_config['max_attempts'],
                    intervals=retry_config['intervals'],
                )
                if klines:
                    inserted = self.db.insert_min5_klines(klines)
                    total_new += inserted
            except (TDXConnectionError, TDXDataError) as e:
                logger.error(f"Min5 sync failed for {code}: {e}")
                self.failure_counts['min5'] += 1

        logger.info(f"Min5 sync complete. New rows: {total_new}")

    # ── Lifecycle ────────────────────────────────────────────────

    def start(self):
        sched_cfg = self.config['scheduler']

        # Daily sync at configured time
        daily_h, daily_m = sched_cfg['daily_sync_time'].split(':')
        self._scheduler.add_job(
            self.sync_daily,
            CronTrigger(hour=int(daily_h), minute=int(daily_m)),
            id='daily_sync',
            name='Daily K-line sync',
            misfire_grace_time=600,
        )

        # 5-min sync every N minutes during market hours
        interval = sched_cfg['min5_interval']
        self._scheduler.add_job(
            self.sync_min5,
            IntervalTrigger(minutes=interval),
            id='min5_sync',
            name='5-min K-line sync',
            misfire_grace_time=60,
        )

        self._scheduler.start()
        logger.info("Scheduler started")

    def stop(self):
        self._scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")

    # ── Status ───────────────────────────────────────────────────

    def get_failure_counts(self) -> dict:
        return dict(self.failure_counts)

    def get_status(self) -> dict:
        return {
            'failure_counts': self.get_failure_counts(),
            'jobs': [
                {'id': j.id, 'name': j.name, 'next_run': str(j.next_run_time)}
                for j in self._scheduler.get_jobs()
            ],
        }
```

- [ ] **Step 4: Run tests to verify they all pass**

Run: `pytest tests/test_scheduler.py -v`
Expected: all 10 tests pass

- [ ] **Step 5: Commit**

```bash
git add scheduler.py tests/test_scheduler.py
git commit -m "feat: add scheduler module with trading day filtering"
```

---

### Task 5: Flask Application & Templates

**Files:**
- Create: `app.py`
- Create: `templates/base.html`
- Create: `templates/dashboard.html`
- Create: `templates/index_list.html`
- Create: `templates/data_view.html`
- Create: `static/style.css`
- Create: `tests/test_app.py`

**Interfaces:**
- Consumes: `Database` instance, `Scheduler` instance, `config` dict (via `create_app`)
- Produces: Flask application with all routes

```python
def create_app(db, scheduler, config) -> Flask
```

- [ ] **Step 1: Write tests/test_app.py**

```python
import pytest
from unittest.mock import MagicMock, patch


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.get_code_counts.return_value = {'indexes': 2, 'sectors': 1, 'stocks': 3}
    db.get_db_file_size.return_value = '12.3 KB'
    db.get_latest_sync_times.return_value = {
        'latest_daily': '2026-06-20',
        'latest_min5': '2026-06-20 14:55:00',
    }
    db.get_codes.return_value = [
        {'code': '000001', 'name': '上证指数'},
        {'code': '399001', 'name': '深证成指'},
    ]
    db.get_all_codes.return_value = [
        {'code': '000001', 'name': '上证指数', 'source': 'indexes'},
        {'code': '880401', 'name': '医药', 'source': 'sectors'},
    ]
    db.get_daily_klines.return_value = [
        {'trade_date': '2026-06-20', 'code': '600036', 'name': '招商银行',
         'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6}
    ]
    db.get_min5_klines.return_value = []
    return db


@pytest.fixture
def mock_scheduler():
    s = MagicMock()
    s.get_failure_counts.return_value = {'daily': 0, 'min5': 0}
    return s


@pytest.fixture
def test_app(mock_db, mock_scheduler, test_config):
    from app import create_app
    app = create_app(mock_db, mock_scheduler, test_config)
    app.config['TESTING'] = True
    return app


@pytest.fixture
def client(test_app):
    return test_app.test_client()


class TestDashboardPage:
    def test_dashboard_returns_200(self, client):
        rv = client.get('/')
        assert rv.status_code == 200
        assert '仪表盘' in rv.data.decode('utf-8')

    def test_dashboard_shows_counts(self, client, mock_db):
        rv = client.get('/')
        html = rv.data.decode('utf-8')
        assert '2' in html  # indexes count
        assert '3' in html  # stocks count

    def test_dashboard_shows_tdx_status(self, client):
        with patch('app.check_tdx_available', return_value=True):
            rv = client.get('/')
            assert '已连接' in rv.data.decode('utf-8')


class TestListPages:
    def test_indexes_page(self, client, mock_db):
        rv = client.get('/indexes')
        assert rv.status_code == 200
        assert '重要指数' in rv.data.decode('utf-8')

    def test_sectors_page(self, client):
        rv = client.get('/sectors')
        assert rv.status_code == 200
        assert '重要板块' in rv.data.decode('utf-8')

    def test_stocks_page(self, client):
        rv = client.get('/stocks')
        assert rv.status_code == 200
        assert '重要股票' in rv.data.decode('utf-8')


class TestDataViewPage:
    def test_data_view_page(self, client):
        rv = client.get('/data')
        assert rv.status_code == 200
        assert '数据查看' in rv.data.decode('utf-8')


class TestApiAddCode:
    def test_add_code_success(self, client, mock_db):
        rv = client.post('/api/indexes/add', data={
            'code': '000016',
            'name': '上证50',
        })
        assert rv.status_code == 200
        mock_db.add_code.assert_called_once_with('indexes', '000016', '上证50')

    def test_add_code_missing_field(self, client):
        rv = client.post('/api/indexes/add', data={'code': '000016'})
        assert rv.status_code == 400

    def test_add_code_invalid_table(self, client):
        rv = client.post('/api/bogus/add', data={'code': 'x', 'name': 'x'})
        assert rv.status_code == 404


class TestApiDeleteCode:
    def test_delete_code_success(self, client, mock_db):
        rv = client.delete('/api/indexes/000001')
        assert rv.status_code == 200
        mock_db.delete_code.assert_called_once_with('indexes', '000001')


class TestApiRenameCode:
    def test_rename_code_success(self, client, mock_db):
        rv = client.put('/api/indexes/000001/rename', data={'name': '新名称'})
        assert rv.status_code == 200
        mock_db.update_name.assert_called_once_with('indexes', '000001', '新名称')


class TestApiInitData:
    def test_init_data_fetches_and_inserts(self, client, mock_db, mock_scheduler, test_config):
        mock_db.get_codes.return_value = [{'code': '000001', 'name': '上证指数'}]

        with patch('app.fetch_daily_kline') as mock_daily, \
             patch('app.fetch_min5_kline') as mock_min5:
            mock_daily.return_value = [{
                'trade_date': '2026-06-20', 'code': '000001', 'name': '上证指数',
                'open': 3000.0, 'high': 3050.0, 'low': 2990.0, 'close': 3030.0, 'volume': 1e8
            }]
            mock_min5.return_value = [{
                'trade_time': '2026-06-20 09:35:00', 'code': '000001', 'name': '上证指数',
                'open': 3000.0, 'high': 3010.0, 'low': 2995.0, 'close': 3005.0, 'volume': 1e7
            }]

            rv = client.post('/api/indexes/000001/init')
            assert rv.status_code == 200
            mock_db.insert_daily_klines.assert_called_once()
            mock_db.insert_min5_klines.assert_called_once()
```

- [ ] **Step 2: Run tests to verify they all fail**

Run: `pytest tests/test_app.py -v`
Expected: all tests fail with `ModuleNotFoundError`

- [ ] **Step 3: Write static/style.css**

```css
* { box-sizing: border-box; margin: 0; padding: 0; }

body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
    background: #f5f5f5;
    color: #333;
    line-height: 1.6;
}

nav {
    background: #1a1a2e;
    padding: 0 20px;
    display: flex;
    gap: 4px;
}

nav a {
    color: #ccc;
    text-decoration: none;
    padding: 14px 18px;
    font-size: 14px;
    border-bottom: 2px solid transparent;
    transition: color 0.2s, border-color 0.2s;
}

nav a:hover, nav a.active {
    color: #fff;
    border-bottom-color: #4fc3f7;
}

main {
    max-width: 1200px;
    margin: 24px auto;
    padding: 0 20px;
}

h1 { font-size: 22px; margin-bottom: 20px; }

.card {
    background: #fff;
    border-radius: 8px;
    padding: 16px 20px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.12);
}

.status-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
}

.status-grid .card .label {
    font-size: 12px;
    color: #888;
    margin-bottom: 4px;
}

.status-grid .card .value {
    font-size: 18px;
    font-weight: 600;
}

table {
    width: 100%;
    border-collapse: collapse;
    background: #fff;
    border-radius: 8px;
    overflow: hidden;
    box-shadow: 0 1px 3px rgba(0,0,0,0.12);
}

th, td {
    padding: 10px 14px;
    text-align: left;
    border-bottom: 1px solid #eee;
    font-size: 14px;
}

th { background: #fafafa; font-weight: 600; }

tr:hover td { background: #f8f9ff; }

button, .btn {
    display: inline-block;
    padding: 6px 14px;
    border: none;
    border-radius: 4px;
    cursor: pointer;
    font-size: 13px;
    font-family: inherit;
    transition: background 0.2s;
}

.btn-primary { background: #1976d2; color: #fff; }
.btn-primary:hover { background: #1565c0; }
.btn-danger { background: #d32f2f; color: #fff; }
.btn-danger:hover { background: #b71c1c; }
.btn-outline { background: #fff; color: #1976d2; border: 1px solid #1976d2; }
.btn-outline:hover { background: #e3f2fd; }

.inline-form {
    display: flex;
    gap: 8px;
    margin-bottom: 16px;
    align-items: center;
}

.inline-form input {
    padding: 6px 10px;
    border: 1px solid #ccc;
    border-radius: 4px;
    font-size: 14px;
    font-family: inherit;
}

.inline-form input:focus {
    outline: none;
    border-color: #1976d2;
}

.htmx-indicator { opacity: 0; transition: opacity 0.2s; }
.htmx-request .htmx-indicator { opacity: 1; }
.htmx-request.htmx-indicator { opacity: 1; }

.chart-wrapper {
    margin-bottom: 24px;
    background: #fff;
    border-radius: 8px;
    padding: 16px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.12);
}

.filters {
    display: flex;
    gap: 12px;
    margin-bottom: 16px;
    align-items: center;
}

.filters select {
    padding: 6px 10px;
    border: 1px solid #ccc;
    border-radius: 4px;
    font-size: 14px;
    font-family: inherit;
}

.spinner {
    display: inline-block;
    width: 14px;
    height: 14px;
    border: 2px solid #ccc;
    border-top-color: #1976d2;
    border-radius: 50%;
    animation: spin 0.6s linear infinite;
}

@keyframes spin { to { transform: rotate(360deg); } }
```

- [ ] **Step 4: Write templates/base.html**

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>股票数据维护系统</title>
    <script src="https://unpkg.com/htmx.org@2.0.4"></script>
    <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    {% block head %}{% endblock %}
</head>
<body>
    <nav>
        <a href="{{ url_for('dashboard') }}" {% if request.path == '/' %}class="active"{% endif %}>仪表盘</a>
        <a href="{{ url_for('manage_indexes') }}" {% if request.path == '/indexes' %}class="active"{% endif %}>重要指数</a>
        <a href="{{ url_for('manage_sectors') }}" {% if request.path == '/sectors' %}class="active"{% endif %}>重要板块</a>
        <a href="{{ url_for('manage_stocks') }}" {% if request.path == '/stocks' %}class="active"{% endif %}>重要股票</a>
        <a href="{{ url_for('data_view') }}" {% if request.path == '/data' %}class="active"{% endif %}>数据查看</a>
    </nav>
    <main>
        {% block content %}{% endblock %}
    </main>
</body>
</html>
```

- [ ] **Step 5: Write templates/dashboard.html**

```html
{% extends "base.html" %}
{% block content %}
<h1>仪表盘</h1>

<div class="status-grid">
    <div class="card">
        <div class="label">通达信连接状态</div>
        <div class="value">{{ '已连接' if tdx_available else '未连接' }}</div>
    </div>
    <div class="card">
        <div class="label">数据库大小</div>
        <div class="value">{{ db_size }}</div>
    </div>
    <div class="card">
        <div class="label">最近日线同步</div>
        <div class="value">{{ latest_daily or '无数据' }}</div>
    </div>
    <div class="card">
        <div class="label">最近五分钟同步</div>
        <div class="value">{{ latest_min5 or '无数据' }}</div>
    </div>
    <div class="card">
        <div class="label">重要指数数量</div>
        <div class="value">{{ counts.indexes }}</div>
    </div>
    <div class="card">
        <div class="label">重点板块数量</div>
        <div class="value">{{ counts.sectors }}</div>
    </div>
    <div class="card">
        <div class="label">重点股票数量</div>
        <div class="value">{{ counts.stocks }}</div>
    </div>
    <div class="card">
        <div class="label">今日同步失败</div>
        <div class="value">{{ failures.daily + failures.min5 }}</div>
    </div>
</div>
{% endblock %}
```

- [ ] **Step 6: Write templates/index_list.html**

```html
{% extends "base.html" %}
{% block content %}
<h1>{{ title }}</h1>

<form class="inline-form"
      hx-post="{{ url_for('api_add_code', table=table) }}"
      hx-target="#code-table tbody"
      hx-swap="beforeend">
    <input type="text" name="code" placeholder="代码 (如 000001)" required maxlength="6">
    <input type="text" name="name" placeholder="名称" required>
    <button type="submit" class="btn btn-primary">
        添加
        <span class="htmx-indicator spinner"></span>
    </button>
</form>

<table id="code-table">
    <thead>
        <tr>
            <th>代码</th>
            <th>名称</th>
            <th style="width:200px">操作</th>
        </tr>
    </thead>
    <tbody>
        {% for item in codes %}
        <tr id="row-{{ item.code }}">
            <td>{{ item.code }}</td>
            <td>{{ item.name }}</td>
            <td>
                <button class="btn btn-danger btn-sm"
                        hx-delete="{{ url_for('api_delete_code', table=table, code=item.code) }}"
                        hx-target="#row-{{ item.code }}"
                        hx-swap="outerHTML"
                        hx-confirm="确认删除 {{ item.code }}?">删除</button>
                <button class="btn btn-outline btn-sm"
                        hx-post="{{ url_for('api_init_data', table=table, code=item.code) }}"
                        hx-swap="outerHTML">
                    {{ '重新初始化' if item.code in initialized_codes else '初始化数据' }}
                    <span class="htmx-indicator spinner"></span>
                </button>
            </td>
        </tr>
        {% endfor %}
    </tbody>
</table>
{% endblock %}
```

- [ ] **Step 7: Write templates/data_view.html**

```html
{% extends "base.html" %}
{% block head %}
<script src="https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js"></script>
{% endblock %}
{% block content %}
<h1>数据查看</h1>

<div class="filters">
    <select id="code-select" name="code">
        <option value="">-- 选择代码 --</option>
        {% for item in codes %}
        <option value="{{ item.code }}">{{ item.code }} - {{ item.name }}</option>
        {% endfor %}
    </select>
    <select id="period-select" name="period">
        <option value="daily">日线</option>
        <option value="min5">五分钟线</option>
    </select>
    <button class="btn btn-primary" onclick="loadChart()">加载数据</button>
</div>

<div class="chart-wrapper">
    <div id="kline-chart" style="width:100%;height:500px;"></div>
</div>
<div class="chart-wrapper">
    <div id="volume-chart" style="width:100%;height:200px;"></div>
</div>

<table id="data-table">
    <thead>
        <tr>
            <th>日期/时间</th>
            <th>开盘</th>
            <th>收盘</th>
            <th>最高</th>
            <th>最低</th>
            <th>成交量</th>
        </tr>
    </thead>
    <tbody>
        <tr><td colspan="6">请选择代码并加载数据</td></tr>
    </tbody>
</table>

<script>
var klineChart = echarts.init(document.getElementById('kline-chart'));
var volumeChart = echarts.init(document.getElementById('volume-chart'));

function loadChart() {
    var code = document.getElementById('code-select').value;
    var period = document.getElementById('period-select').value;
    if (!code) return;

    fetch('/api/kline/' + encodeURIComponent(code) + '?period=' + period + '&limit=200')
        .then(function(r) { return r.json(); })
        .then(function(resp) {
            if (!resp.data || resp.data.length === 0) {
                alert('无数据');
                return;
            }
            var dates = [], ohlc = [], volumes = [];
            resp.data.forEach(function(d) {
                dates.push(d.date);
                ohlc.push([d.open, d.close, d.low, d.high]);
                volumes.push(d.volume);
            });

            klineChart.setOption({
                tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
                grid: { left: '8%', right: '2%', top: 20 },
                xAxis: { data: dates, axisLabel: { rotate: 45, fontSize: 10 } },
                yAxis: { scale: true },
                series: [{
                    type: 'candlestick',
                    data: ohlc,
                    itemStyle: { color: '#d32f2f', color0: '#2e7d32', borderColor: '#d32f2f', borderColor0: '#2e7d32' }
                }]
            });

            volumeChart.setOption({
                grid: { left: '8%', right: '2%', top: 10, bottom: 30 },
                xAxis: { data: dates, axisLabel: { show: false } },
                yAxis: {},
                series: [{
                    type: 'bar',
                    data: volumes,
                    itemStyle: { color: function(p) {
                        return ohlc[p.dataIndex][1] >= ohlc[p.dataIndex][0] ? '#d32f2f' : '#2e7d32';
                    }}
                }]
            });

            // Render table
            var tbody = document.querySelector('#data-table tbody');
            var html = '';
            for (var i = resp.data.length - 1; i >= 0; i--) {
                var d = resp.data[i];
                html += '<tr><td>' + d.date + '</td><td>' + d.open + '</td><td>' + d.close
                      + '</td><td>' + d.high + '</td><td>' + d.low + '</td><td>' + d.volume + '</td></tr>';
            }
            tbody.innerHTML = html;
        })
        .catch(function(e) { alert('加载失败: ' + e); });
}

window.addEventListener('resize', function() {
    klineChart.resize();
    volumeChart.resize();
});
</script>
{% endblock %}
```

- [ ] **Step 8: Write app.py**

```python
from flask import Flask, render_template, request, jsonify, current_app

from db import Database
from scheduler import Scheduler
from tdx import check_tdx_available, fetch_daily_kline, fetch_min5_kline


PAGE_TITLES = {
    'indexes': '重要指数',
    'sectors': '重要板块',
    'stocks': '重要股票',
}


def create_app(db: Database, scheduler: Scheduler, config: dict) -> Flask:
    app = Flask(__name__)
    app.config['db'] = db
    app.config['scheduler'] = scheduler
    app.config['stock_config'] = config

    # ── Page routes ──────────────────────────────────────────────

    @app.route('/')
    def dashboard():
        db = current_app.config['db']
        scheduler = current_app.config['scheduler']
        cfg = current_app.config['stock_config']
        tdx_avail = check_tdx_available(
            cfg['tdx']['tcp_host'], cfg['tdx']['tcp_port'], cfg['tdx']['timeout']
        )
        sync_times = db.get_latest_sync_times()
        return render_template('dashboard.html',
                               tdx_available=tdx_avail,
                               db_size=db.get_db_file_size(),
                               latest_daily=sync_times['latest_daily'],
                               latest_min5=sync_times['latest_min5'],
                               counts=db.get_code_counts(),
                               failures=scheduler.get_failure_counts())

    @app.route('/indexes')
    def manage_indexes():
        db = current_app.config['db']
        codes = db.get_codes('indexes')
        return render_template('index_list.html',
                               title=PAGE_TITLES['indexes'], table='indexes',
                               codes=codes, initialized_codes=_initialized_set(db))

    @app.route('/sectors')
    def manage_sectors():
        db = current_app.config['db']
        codes = db.get_codes('sectors')
        return render_template('index_list.html',
                               title=PAGE_TITLES['sectors'], table='sectors',
                               codes=codes, initialized_codes=_initialized_set(db))

    @app.route('/stocks')
    def manage_stocks():
        db = current_app.config['db']
        codes = db.get_codes('stocks')
        return render_template('index_list.html',
                               title=PAGE_TITLES['stocks'], table='stocks',
                               codes=codes, initialized_codes=_initialized_set(db))

    @app.route('/data')
    def data_view():
        db = current_app.config['db']
        return render_template('data_view.html', codes=db.get_all_codes())

    # ── API routes ───────────────────────────────────────────────

    TABLE_MAP = Database.TABLE_MAP

    @app.route('/api/<table>/add', methods=['POST'])
    def api_add_code(table):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        code = request.form.get('code', '').strip()
        name = request.form.get('name', '').strip()
        if not code or not name:
            return 'Code and name required', 400
        db = current_app.config['db']
        db.add_code(table, code, name)
        return render_template('_code_row.html', table=table, code=code, name=name)

    @app.route('/api/<table>/<code>', methods=['DELETE'])
    def api_delete_code(table, code):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        db = current_app.config['db']
        db.delete_code(table, code)
        return ''

    @app.route('/api/<table>/<code>/rename', methods=['PUT'])
    def api_rename_code(table, code):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        name = request.form.get('name', '').strip()
        if not name:
            return 'Name required', 400
        db = current_app.config['db']
        db.update_name(table, code, name)
        return name

    @app.route('/api/<table>/<code>/init', methods=['POST'])
    def api_init_data(table, code):
        if table not in TABLE_MAP:
            return 'Invalid table', 404
        db = current_app.config['db']
        cfg = current_app.config['stock_config']
        try:
            daily = fetch_daily_kline(code, cfg['tdx']['data_path'], count=200)
            if daily:
                db.insert_daily_klines(daily)
            min5 = fetch_min5_kline(code, cfg['tdx']['tcp_host'], cfg['tdx']['tcp_port'], count=200)
            if min5:
                db.insert_min5_klines(min5)
        except Exception as e:
            return f'初始化失败: {e}', 500
        return f'初始化完成: {len(daily)} 条日线, {len(min5)} 条五分钟线'

    @app.route('/api/kline/<code>')
    def api_get_kline(code):
        db = current_app.config['db']
        period = request.args.get('period', 'daily')
        limit = int(request.args.get('limit', 200))
        if period == 'min5':
            rows = db.get_min5_klines(code, limit)
            data = [{'date': r['trade_time'], 'open': r['open'], 'close': r['close'],
                     'high': r['high'], 'low': r['low'], 'volume': r['volume']}
                    for r in rows]
        else:
            rows = db.get_daily_klines(code, limit)
            data = [{'date': r['trade_date'], 'open': r['open'], 'close': r['close'],
                     'high': r['high'], 'low': r['low'], 'volume': r['volume']}
                    for r in rows]
        return jsonify({'code': code, 'period': period, 'data': data})

    return app


def _initialized_set(db: Database) -> set:
    """Codes that have at least one daily kline row (i.e., initialized)."""
    all_codes = db.get_all_codes()
    initialized = set()
    for c in all_codes:
        klines = db.get_daily_klines(c['code'], limit=1)
        if klines:
            initialized.add(c['code'])
    return initialized
```

- [ ] **Step 9: Create templates/_code_row.html (partial for htmx add)**

```html
<tr id="row-{{ code }}">
    <td>{{ code }}</td>
    <td>{{ name }}</td>
    <td>
        <button class="btn btn-danger btn-sm"
                hx-delete="{{ url_for('api_delete_code', table=table, code=code) }}"
                hx-target="#row-{{ code }}"
                hx-swap="outerHTML"
                hx-confirm="确认删除 {{ code }}?">删除</button>
        <button class="btn btn-outline btn-sm"
                hx-post="{{ url_for('api_init_data', table=table, code=code) }}"
                hx-swap="outerHTML">初始化数据
            <span class="htmx-indicator spinner"></span>
        </button>
    </td>
</tr>
```

- [ ] **Step 10: Run tests to verify they pass**

Run: `pytest tests/test_app.py -v`
Expected: all tests pass (13 tests)

- [ ] **Step 11: Commit**

```bash
git add app.py templates/ static/ tests/test_app.py
git commit -m "feat: add Flask app with all pages and API routes"
```

---

### Task 6: Entry Point

**Files:**
- Create: `run.py`

**Interfaces:**
- Consumes: All modules (db, tdx, scheduler, app)
- Produces: Runnable application entry point

- [ ] **Step 1: Write run.py**

```python
import logging
import sys

import yaml

from db import Database
from scheduler import Scheduler
from app import create_app


def main():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)],
    )

    with open('config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)

    db = Database(config['database']['path'])
    db.init_tables()

    scheduler = Scheduler(db, config)
    scheduler.start()

    app = create_app(db, scheduler, config)
    try:
        app.run(debug=True, host='127.0.0.1', port=5000)
    finally:
        scheduler.stop()


if __name__ == '__main__':
    main()
```

- [ ] **Step 2: Verify import chain works**

Run: `python -c "import yaml; from db import Database; from scheduler import Scheduler; from app import create_app; from tdx import check_tdx_available; print('All imports OK')"`
Expected: `All imports OK`

- [ ] **Step 3: Commit**

```bash
git add run.py
git commit -m "feat: add application entry point"
```

---

### Task 7: Integration Smoke Test

- [ ] **Step 1: Start the app and verify it boots**

Run: `python run.py`
Expected: Flask starts on `127.0.0.1:5000`, scheduler starts in background

- [ ] **Step 2: Open browser and verify pages load**

Open `http://127.0.0.1:5000/` in a browser.
Expected: Dashboard renders with all status cards. Navigate to each page to verify.

- [ ] **Step 3: Run full test suite one last time**

Run: `pytest tests/ -v`
Expected: all ~47 tests pass

- [ ] **Step 4: Final commit**

```bash
git add -A
git commit -m "chore: final integration verification"
```

---

## Test Summary

| Test File | Test Count | Coverage |
|-----------|------------|----------|
| test_db.py | 17 | All CRUD, kline I/O, stats, edge cases |
| test_tdx.py | 7 | Daily/min5 fetch, market detection, error handling, connectivity check |
| test_scheduler.py | 10 | Trading day logic, sync flow, failure counting, time window |
| test_app.py | 13 | Page rendering, API endpoints, init flow |
| **Total** | **47** | |

Each task is independently testable. After Task 2, db.py is fully operational. After Task 3, tdx.py is fully operational. After Task 4, the scheduler can be tested. Task 5 builds the full web UI on top. Task 6 wires everything together.
