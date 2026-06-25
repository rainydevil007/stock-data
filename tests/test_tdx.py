import json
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
            MockReader.return_value.get_df_by_code.return_value = mock_df
            from tdx import fetch_daily_kline
            result = fetch_daily_kline('000001', 'C:\\tdx\\vipdoc', 200)

        assert len(result) == 2
        assert result[0] == {
            'trade_date': '2026-06-20', 'code': '000001', 'name': '000001',
            'open': 10.0, 'high': 11.0, 'low': 9.5, 'close': 10.5, 'volume': 1e6
        }

    def test_passes_correct_exchange_for_shanghai_code(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20'],
            'open': [10.0], 'close': [10.5], 'high': [11.0], 'low': [9.5],
            'volume': [1e6],
        })

        with patch('tdx.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df_by_code.return_value = mock_df
            from tdx import fetch_daily_kline
            fetch_daily_kline('600036', 'C:\\tdx\\vipdoc')

            MockReader.return_value.get_df_by_code.assert_called_once_with('600036', 'sh')

    def test_passes_correct_exchange_for_shenzhen_code(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20'],
            'open': [10.0], 'close': [10.5], 'high': [11.0], 'low': [9.5],
            'volume': [1e6],
        })

        with patch('tdx.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df_by_code.return_value = mock_df
            from tdx import fetch_daily_kline
            fetch_daily_kline('000001', 'C:\\tdx\\vipdoc')

            MockReader.return_value.get_df_by_code.assert_called_once_with('000001', 'sz')

    def test_raises_tdx_data_error_on_file_not_found(self):
        with patch('tdx.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df_by_code.side_effect = FileNotFoundError()
            from tdx import fetch_daily_kline, TDXDataError
            with pytest.raises(TDXDataError):
                fetch_daily_kline('000001', 'C:\\tdx\\vipdoc')

    def test_retry_on_transient_exception(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20'],
            'open': [10.0], 'close': [10.5], 'high': [11.0], 'low': [9.5],
            'volume': [1e6],
        })

        with patch('tdx.TdxDailyBarReader') as MockReader:
            instance = MockReader.return_value
            instance.get_df_by_code.side_effect = [PermissionError("transient"), mock_df]
            from tdx import fetch_daily_kline
            result = fetch_daily_kline('000001', 'C:\\tdx\\vipdoc', 200)

        assert len(result) == 1
        assert result[0]['code'] == '000001'
        assert instance.get_df_by_code.call_count == 2

    def test_no_retry_on_tdx_data_error(self):
        with patch('tdx.TdxDailyBarReader') as MockReader:
            instance = MockReader.return_value
            instance.get_df_by_code.side_effect = FileNotFoundError()
            from tdx import fetch_daily_kline, TDXDataError
            with pytest.raises(TDXDataError):
                fetch_daily_kline('000001', 'C:\\tdx\\vipdoc')
            assert instance.get_df_by_code.call_count == 1


class TestFetchMin5Kline:
    KLINE_URL = 'http://test.example.com/api'

    def _mock_response(self, code=0, tcode='sz000001', m5_data=None):
        if m5_data is None:
            m5_data = [
                ['202606201035', '10.0', '10.5', '11.0', '9.5', '100000.0', {}, '1.0'],
                ['202606201040', '10.5', '10.8', '11.5', '10.0', '200000.0', {}, '1.5'],
            ]
        body = json.dumps({
            'code': code,
            'msg': '',
            'data': {tcode: {'m5': m5_data}},
        }).encode('utf-8')

        mock = MagicMock()
        mock.read.return_value = body
        mock.__enter__.return_value = mock
        mock.__exit__.return_value = False
        return mock

    def test_returns_formatted_kline_list(self):
        mock_resp = self._mock_response()
        with patch('tdx.urllib.request.urlopen', return_value=mock_resp):
            from tdx import fetch_min5_kline
            result = fetch_min5_kline('000001', self.KLINE_URL, 200)

        assert len(result) == 2
        assert result[0]['code'] == '000001'
        assert result[0]['open'] == 10.0
        assert result[0]['close'] == 10.5
        assert result[0]['high'] == 11.0
        assert result[0]['low'] == 9.5
        assert result[0]['volume'] == 100000.0
        assert '10:35' in result[0]['trade_time']

        assert result[1]['code'] == '000001'
        assert result[1]['open'] == 10.5
        assert result[1]['close'] == 10.8
        assert result[1]['high'] == 11.5
        assert result[1]['low'] == 10.0
        assert result[1]['volume'] == 200000.0
        assert result[1]['trade_time'] == '2026-06-20 10:40:00'

    def test_raises_tdx_connection_error_on_network_failure(self):
        with patch('tdx.urllib.request.urlopen', side_effect=OSError("network error")):
            from tdx import fetch_min5_kline, TDXConnectionError
            with pytest.raises(TDXConnectionError):
                fetch_min5_kline('000001', self.KLINE_URL)

    def test_retry_on_connection_error(self):
        mock_fail = MagicMock()
        def fail_read():
            raise OSError("transient")
        mock_fail.read = fail_read
        mock_fail.__enter__.return_value = mock_fail
        mock_fail.__exit__.return_value = False

        mock_ok = self._mock_response()

        with patch('tdx.urllib.request.urlopen', side_effect=[mock_fail, mock_ok]):
            from tdx import fetch_min5_kline
            result = fetch_min5_kline('000001', self.KLINE_URL, 200)

        assert len(result) == 2
        assert result[0]['code'] == '000001'

    def test_shanghai_code_uses_sh_prefix(self):
        """600036 should be prefixed as sh600036 for Tencent API."""
        import urllib.request as irlib
        mock_ok = MagicMock()
        body = json.dumps({
            'code': 0, 'msg': '',
            'data': {'sh600036': {'m5': []}},
        }).encode('utf-8')
        mock_ok.read.return_value = body
        mock_ok.__enter__.return_value = mock_ok
        mock_ok.__exit__.return_value = False

        with patch('tdx.urllib.request.urlopen', return_value=mock_ok) as mock_urlopen:
            from tdx import fetch_min5_kline
            fetch_min5_kline('600036', self.KLINE_URL, 200)

            args = mock_urlopen.call_args[0][0]
            assert hasattr(args, 'full_url') or hasattr(args, 'get_full_url')
            url_str = getattr(args, 'full_url', str(args))
            assert 'sh600036' in str(url_str) or 'sh600036' in url_str

    def test_raises_tdx_data_error_on_api_error(self):
        mock_resp = self._mock_response(code=1, m5_data=[])
        with patch('tdx.urllib.request.urlopen', return_value=mock_resp):
            from tdx import fetch_min5_kline, TDXDataError
            with pytest.raises(TDXDataError):
                fetch_min5_kline('000001', self.KLINE_URL)

    def test_returns_empty_list_when_no_data(self):
        mock_resp = self._mock_response(m5_data=[])
        with patch('tdx.urllib.request.urlopen', return_value=mock_resp):
            from tdx import fetch_min5_kline
            result = fetch_min5_kline('000001', self.KLINE_URL)
            assert result == []


class TestCheckTdxAvailable:
    def test_returns_true_when_path_has_day_files(self, tmp_path):
        vipdoc = tmp_path / 'vipdoc'
        sh_lday = vipdoc / 'sh' / 'lday'
        sh_lday.mkdir(parents=True)
        (sh_lday / 'sh600036.day').touch()

        from tdx import check_tdx_available
        assert check_tdx_available(str(vipdoc))

    def test_returns_false_when_path_missing(self):
        from tdx import check_tdx_available
        assert not check_tdx_available('Z:\\nonexistent\\path')

    def test_returns_false_when_path_has_no_day_files(self, tmp_path):
        vipdoc = tmp_path / 'empty_vipdoc'
        vipdoc.mkdir(parents=True)
        (vipdoc / 'sh').mkdir()

        from tdx import check_tdx_available
        assert not check_tdx_available(str(vipdoc))
