# Code Review Fix Report

Date: 2026-06-25

## Critical Fixes

### 1. tdx.py: fetch_min5_kline OrderedDict integer indexing (tdx.py:109-120)
**Problem:** `_fetch()` accessed `get_security_bars` result rows with integer indices (`row[0]`, `row[1]`, etc.), but pytdx returns `OrderedDict` with string keys.
**Fix:** Changed to dict key access (`row['year']`, `row['month']`, `row['open']`, etc.). Also removed the `_format_min5_time` call in favor of inline f-string formatting matching the requested pattern.
**Tests updated:** `tests/test_tdx.py` - `test_returns_formatted_kline_list` and `test_retry_on_connection_error` changed from tuples to dicts with string keys.

### 2. db.py: ECharts candlestick chart reverse order (db.py:164-174)
**Problem:** `get_daily_klines` and `get_min5_klines` returned newest-first (ORDER BY DESC), but ECharts candlestick expects oldest-first.
**Fix:** Added `[::-1]` reversal to both methods so they return oldest-first.
**Template fix:** Removed manual reverse loop in `templates/data_view.html` table rendering (line 96: `for (var i = resp.data.length - 1; i >= 0; i--)` changed to `for (var i = 0; i < resp.data.length; i++)`).
**Tests updated:** `tests/test_db.py` - `test_insert_and_get_daily_klines` assertion changed from `'2026-06-02' # newest first` to `'2026-06-01' # oldest first`.

### 3. scheduler.py: _in_min5_window hardcodes times (scheduler.py:27-32)
**Problem:** Used hardcoded `9, 25` and `15, 5` instead of reading from config.yaml.
**Fix:** Now parses `min5_start` and `min5_end` from `self.config['scheduler']`.

## Important Fixes

### 4. app.py: _initialized_set N+1 queries (app.py:141-149)
**Problem:** Looped through all codes and called `get_daily_klines` per code, causing N+1 queries.
**Fix:** Replaced with single SQL: `SELECT DISTINCT code FROM daily_kline`.

### 5. requirements.txt: missing pandas (requirements.txt)
**Problem:** pandas was imported in test_tdx.py and used by pytdx but not listed.
**Fix:** Added `pandas>=2.0`.

### 6. app.py: no SECRET_KEY (app.py:15-16)
**Problem:** Flask app had no SECRET_KEY set, causing session/CSRF issues.
**Fix:** Added `app.config['SECRET_KEY'] = 'stock-data-local-dev'` in `create_app()`.

### 7. scheduler.py: bare except Exception (scheduler.py:63,98)
**Problem:** Both `sync_daily` and `sync_min5` used bare `except Exception as e:`, potentially swallowing critical errors.
**Fix:** Changed to `except (TDXConnectionError, TDXDataError) as e:`.
**Imports added:** `TDXConnectionError, TDXDataError` imported from tdx in scheduler.py.
**Tests updated:** `tests/test_scheduler.py` - import `TDXConnectionError`, change `Exception("Connection error")` to `TDXConnectionError("Connection error")`.

### 8. templates/_code_row.html: always shows "初始化数据" (_code_row.html:12, app.py:83)
**Problem:** The add-code API handler rendered `_code_row.html` without `initialized_codes`, so the button always showed "初始化数据" instead of matching index_list.html behavior.
**Fix:** Updated `_code_row.html` to use the same conditional as `index_list.html`: `{{ '重新初始化' if code in initialized_codes else '初始化数据' }}`. Updated `api_add_code` route to pass `initialized_codes=_initialized_set(db)` to the template context.

## Test Results

All 56 tests passed:
```
============================= 56 passed in 25.09s =============================
```
