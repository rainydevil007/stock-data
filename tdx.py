import time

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


def _clean_code(code: str) -> str:
    """Remove 'sz' or 'sh' prefix from code if present."""
    if code.startswith(('sh', 'sz')):
        return code[2:]
    return code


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
    if intervals is None:
        intervals = [3, 10, 30]
    clean = _clean_code(code)

    def _fetch():
        reader = TdxDailyBarReader()
        prefix = _get_file_prefix(clean)
        file_path = f"{data_path}\\{prefix}{clean}.day"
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


def _format_min5_time(date_int: int, time_int: int) -> str:
    """Convert TDX int date/time to 'YYYY-MM-DD HH:MM:SS' string."""
    date_str = str(date_int)
    time_str = str(time_int).zfill(6)
    return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]} {time_str[:2]}:{time_str[2:4]}:{time_str[4:6]}"


def fetch_min5_kline(code: str, host: str, port: int, count: int = 200,
                     max_attempts: int = 3, intervals: list[int] = None) -> list[dict]:
    if intervals is None:
        intervals = [3, 10, 30]
    clean = _clean_code(code)

    def _fetch():
        market = _get_market(clean)
        try:
            with TdxHq_API() as api:
                api.connect(host, port)
                data = api.get_security_bars(0, market, clean, 0, count)
        except Exception as e:
            raise TDXConnectionError(f"Cannot connect to TDX {host}:{port}: {e}")

        if data is None or len(data) == 0:
            return []

        results = []
        for row in data:
            results.append({
                'trade_time': f"{row['year']}-{row['month']:02d}-{row['day']:02d} "
                              f"{row['hour']:02d}:{row['minute']:02d}:00",
                'code': clean,
                'name': clean,
                'open': float(row['open']),
                'close': float(row['close']),
                'high': float(row['high']),
                'low': float(row['low']),
                'volume': float(row['vol']),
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
