import json
import time
import urllib.request


class TDXConnectionError(Exception):
    """Raised when a transient data fetch error occurs (retryable)."""


class TDXDataError(Exception):
    """Raised when data cannot be parsed (non-retryable)."""


def _parse_code(code: str) -> tuple[str, str, str]:
    """Parse code into (clean_code, market, tencent_code).

    Supports explicit sh/sz prefix: 'sh000001' -> ('000001', 'sh', 'sh000001')
    Without prefix, detects by first digit: 6/68/9 -> sh, 0/3/8 -> sz
    """
    if code.startswith(('sh', 'sz')):
        clean = code[2:]
        market = code[:2]
    elif code.startswith(('6', '68', '9')):
        clean = code
        market = 'sh'
    else:
        clean = code
        market = 'sz'
    return clean, market, f'{market}{clean}'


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


def _make_request(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def fetch_daily_kline(code: str, fq_url: str, count: int = 200,
                      max_attempts: int = 3, intervals: list[int] = None) -> list[dict]:
    """Fetch daily kline via Tencent fqkline API with qfq (forward-adjusted)."""
    if intervals is None:
        intervals = [3, 10, 30]
    clean, market, tcode = _parse_code(code)

    def _fetch():
        url = f'{fq_url}?param={tcode},day,,,{count},qfq'
        data = _make_request(url)

        if data.get('code') != 0:
            raise TDXDataError(f"Tencent daily API error: {data.get('msg', 'unknown')}")

        stock_data = data.get('data', {}).get(tcode, {})
        # qfqday for stocks (forward-adjusted), day for indexes (no adjustment needed)
        rows = stock_data.get('qfqday') or stock_data.get('day') or []

        results = []
        for row in rows:
            # fqkline format: [date, open, close, high, low, volume]
            results.append({
                'trade_date': row[0],
                'code': clean,
                'name': clean,
                'open': float(row[1]),
                'close': float(row[2]),
                'high': float(row[3]),
                'low': float(row[4]),
                'volume': float(row[5]),
            })
        return results

    return _retry(_fetch, max_attempts, intervals)


def fetch_daily_kline_tdx(code: str, data_path: str, count: int = 200,
                          max_attempts: int = 3, intervals: list[int] = None) -> list[dict]:
    """Fallback: fetch daily kline via TDX local .day file (unadjusted)."""
    if intervals is None:
        intervals = [3, 10, 30]
    clean, market, _ = _parse_code(code)
    from pytdx.reader import TdxDailyBarReader

    def _fetch():
        reader = TdxDailyBarReader()
        reader.vipdoc_path = data_path
        try:
            df = reader.get_df_by_code(clean, market)
        except Exception as e:
            msg = str(e).lower()
            type_name = type(e).__name__.lower()
            if 'filenotfound' in type_name or 'no tdx kline data' in msg or 'file not found' in msg:
                raise TDXDataError(f"Daily data not found for {code}: {e}")
            raise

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
                'code': clean,
                'name': clean,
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
    """Fetch 5-minute kline via Tencent mkline API."""
    if intervals is None:
        intervals = [3, 10, 30]
    clean, market, tcode = _parse_code(code)

    def _fetch():
        url = f'{kline_url}?param={tcode},m5,,{count}'
        data = _make_request(url)

        if data.get('code') != 0:
            raise TDXDataError(f"Tencent API error: {data.get('msg', 'unknown')}")

        rows = data.get('data', {}).get(tcode, {}).get('m5', [])

        # mkline m5 format: [datetime, open, close, high, low, volume, {}, pct]
        results = []
        for row in rows:
            dt = row[0]
            results.append({
                'trade_time': f'{dt[:4]}-{dt[4:6]}-{dt[6:8]} {dt[8:10]}:{dt[10:12]}:00',
                'code': clean,
                'name': clean,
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
