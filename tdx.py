import json
import time
import urllib.request

from pytdx.reader import TdxDailyBarReader, TdxLCMinBarReader


class TDXConnectionError(Exception):
    """Raised when a transient data fetch error occurs (retryable)."""


class TDXDataError(Exception):
    """Raised when data cannot be parsed or file not found (non-retryable)."""


def _detect_market(code: str) -> str:
    """Return exchange string for TDX: 'sh' or 'sz'."""
    if code.startswith(('6', '68', '9')):
        return 'sh'
    return 'sz'


def _get_tencent_code(code: str) -> str:
    """Prepend sh/sz for Tencent API."""
    return f'{_detect_market(code)}{code}'


def _retry(fn, max_attempts: int, intervals: list[int]):
    last_exc = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except TDXDataError:
            raise
        except Exception as e:
            last_exc = e
            if attempt < max_attempts - 1:
                wait = intervals[min(attempt, len(intervals) - 1)]
                time.sleep(wait)
    raise TDXConnectionError(f"Failed after {max_attempts} attempts: {last_exc}")


def fetch_daily_kline(code: str, data_path: str, count: int = 200,
                      max_attempts: int = 3, intervals: list[int] = None) -> list[dict]:
    """Fetch daily kline via TDX local .day file reader."""
    if intervals is None:
        intervals = [3, 10, 30]
    exchange = _detect_market(code)

    def _fetch():
        reader = TdxDailyBarReader()
        reader.vipdoc_path = data_path
        try:
            df = reader.get_df_by_code(code, exchange)
        except Exception as e:
            msg = str(e).lower()
            type_name = type(e).__name__.lower()
            if 'filenotfound' in type_name or 'no tdx kline data' in msg or 'file not found' in msg:
                raise TDXDataError(f"Daily data not found for {code}: {e}")
            raise  # Transient/unknown errors → retried by _retry

        if df is None or df.empty:
            return []

        recent = df.tail(count)
        results = []
        for idx, row in recent.iterrows():
            try:
                date_str = str(row['date'])[:10]
            except (KeyError, TypeError):
                date_str = str(idx)[:10]
            results.append({
                'trade_date': date_str,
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


def fetch_min5_kline(code: str, kline_url: str, count: int = 200,
                     max_attempts: int = 3, intervals: list[int] = None) -> list[dict]:
    """Fetch 5-minute kline via Tencent Finance HTTP API."""
    if intervals is None:
        intervals = [3, 10, 30]
    tcode = _get_tencent_code(code)

    def _fetch():
        url = f'{kline_url}?param={tcode},m5,,{count}'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))
        except Exception as e:
            raise TDXConnectionError(f"Tencent API unreachable: {e}")

        if data.get('code') != 0:
            raise TDXDataError(f"Tencent API error: {data.get('msg', 'unknown')}")

        rows = data.get('data', {}).get(tcode, {}).get('m5', [])
        if not rows:
            return []

        # Tencent format: [datetime, open, close, high, low, volume, {}, pct]
        results = []
        for row in rows:
            dt = row[0]
            results.append({
                'trade_time': f'{dt[:4]}-{dt[4:6]}-{dt[6:8]} {dt[8:10]}:{dt[10:12]}:00',
                'code': code,
                'name': code,
                'open': float(row[1]),
                'close': float(row[2]),
                'high': float(row[3]),
                'low': float(row[4]),
                'volume': float(row[5]),
            })
        return results

    return _retry(_fetch, max_attempts, intervals)


def check_tdx_available(data_path: str) -> bool:
    """Check whether TDX vipdoc directory is accessible and has data."""
    import os
    if not os.path.isdir(data_path):
        return False
    for market in ('sh', 'sz'):
        lday = os.path.join(data_path, market, 'lday')
        if os.path.isdir(lday) and any(f.endswith('.day') for f in os.listdir(lday)):
            return True
    return False
