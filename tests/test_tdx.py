import json
import pytest
from unittest.mock import patch, MagicMock


class TestParseCode:
    def test_strips_sh_prefix(self):
        from tdx import _parse_code
        clean, market, tcode = _parse_code('sh000001')
        assert clean == '000001'
        assert market == 'sh'
        assert tcode == 'sh000001'

    def test_strips_sz_prefix(self):
        from tdx import _parse_code
        clean, market, tcode = _parse_code('sz300573')
        assert clean == '300573'
        assert market == 'sz'
        assert tcode == 'sz300573'

    def test_detects_shanghai_by_first_digit(self):
        from tdx import _parse_code
        _, market, tcode = _parse_code('600036')
        assert market == 'sh'
        assert tcode == 'sh600036'

    def test_detects_shenzhen_by_default(self):
        from tdx import _parse_code
        _, market, tcode = _parse_code('000001')
        assert market == 'sz'
        assert tcode == 'sz000001'


class TestFetchDailyKline:
    FQ_URL = 'http://test.example.com/fqkline'

    def _mock_response(self, code=0, tcode='sz000001', rows=None):
        if rows is None:
            rows = [
                ['2026-06-24', '38.000', '39.470', '39.850', '37.620', '140215.000'],
                ['2026-06-25', '38.76', '40.30', '41.20', '37.82', '149939.000'],
            ]
        body = json.dumps({'code': code, 'data': {tcode: {'qfqday': rows}}}).encode()
        return MagicMock(read=MagicMock(return_value=body))

    def test_returns_formatted_kline_list(self):
        mock = self._mock_response()
        mock.__enter__ = MagicMock(return_value=mock)
        mock.__exit__ = MagicMock(return_value=False)
        with patch('tdx.urllib.request.urlopen', return_value=mock):
            from tdx import fetch_daily_kline
            result = fetch_daily_kline('sz000001', self.FQ_URL, 200)

        assert len(result) == 2
        assert result[0] == {
            'trade_date': '2026-06-24', 'code': 'sz000001', 'name': 'sz000001',
            'open': 38.0, 'close': 39.47, 'high': 39.85, 'low': 37.62, 'volume': 140215.0
        }

    def test_uses_fqkline_url_correctly(self):
        mock = self._mock_response()
        mock.__enter__ = MagicMock(return_value=mock)
        mock.__exit__ = MagicMock(return_value=False)
        with patch('tdx.urllib.request.urlopen', return_value=mock) as mock_open:
            from tdx import fetch_daily_kline
            fetch_daily_kline('600036', self.FQ_URL, 200)

            called_url = mock_open.call_args[0][0].full_url
            assert self.FQ_URL in called_url
            assert 'sh600036' in called_url
            assert 'qfq' in called_url

    def test_falls_back_to_day_key_for_indexes(self):
        rows = [['2026-06-25', '4100', '4110', '4115', '4090', '500000']]
        mock = self._mock_response(rows=rows)
        mock.__enter__ = MagicMock(return_value=mock)
        mock.__exit__ = MagicMock(return_value=False)
        # Override to only have 'day' key (no qfqday) — like indexes
        body = json.dumps({'code': 0, 'data': {'sh000001': {'day': rows}}}).encode()
        mock.read = MagicMock(return_value=body)

        with patch('tdx.urllib.request.urlopen', return_value=mock):
            from tdx import fetch_daily_kline
            result = fetch_daily_kline('sh000001', self.FQ_URL, 200)

        assert len(result) == 1
        assert result[0]['close'] == 4110.0

    def test_raises_tdx_data_error_on_api_error(self):
        mock = self._mock_response(code=1, rows=[])
        mock.__enter__ = MagicMock(return_value=mock)
        mock.__exit__ = MagicMock(return_value=False)
        with patch('tdx.urllib.request.urlopen', return_value=mock):
            from tdx import fetch_daily_kline, TDXDataError
            with pytest.raises(TDXDataError):
                fetch_daily_kline('000001', self.FQ_URL)

    def test_retry_on_transient_error(self):
        mock_fail = MagicMock()
        mock_fail.read.side_effect = OSError("transient")
        mock_fail.__enter__.return_value = mock_fail
        mock_fail.__exit__.return_value = False

        mock_ok = self._mock_response()
        mock_ok.__enter__ = MagicMock(return_value=mock_ok)
        mock_ok.__exit__ = MagicMock(return_value=False)

        with patch('tdx.urllib.request.urlopen', side_effect=[mock_fail, mock_ok]) as mock_open:
            from tdx import fetch_daily_kline
            result = fetch_daily_kline('000001', self.FQ_URL, 200)

        assert len(result) == 2
        assert mock_open.call_count == 2


class TestFetchDailyKlineTdx:
    """Fallback: TDX local file reader for daily data."""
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

        with patch('pytdx.reader.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df_by_code.return_value = mock_df
            from tdx import fetch_daily_kline_tdx
            result = fetch_daily_kline_tdx('sz000001', 'C:\\tdx\\vipdoc', 200)

        assert len(result) == 2
        assert result[0]['code'] == 'sz000001'

    def test_passes_correct_exchange(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20'],
            'open': [10.0], 'close': [10.5], 'high': [11.0], 'low': [9.5],
            'volume': [1e6],
        })

        with patch('pytdx.reader.TdxDailyBarReader') as MockReader:
            MockReader.return_value.get_df_by_code.return_value = mock_df
            from tdx import fetch_daily_kline_tdx
            fetch_daily_kline_tdx('sh000001', 'C:\\tdx\\vipdoc')
            MockReader.return_value.get_df_by_code.assert_called_once_with('000001', 'sh')


class TestFetchMin5Kline:
    KLINE_URL = 'http://test.example.com/mkline'

    def _mock_response(self, code=0, tcode='sz000001', m5_data=None):
        if m5_data is None:
            m5_data = [
                ['202606201035', '10.0', '10.5', '11.0', '9.5', '100000.0', {}, '1.0'],
                ['202606201040', '10.5', '10.8', '11.5', '10.0', '200000.0', {}, '1.5'],
            ]
        body = json.dumps({'code': code, 'data': {tcode: {'m5': m5_data}}}).encode()
        mock = MagicMock()
        mock.read = MagicMock(return_value=body)
        mock.__enter__ = MagicMock(return_value=mock)
        mock.__exit__ = MagicMock(return_value=False)
        return mock

    def test_returns_formatted_kline_list(self):
        mock = self._mock_response()
        with patch('tdx.urllib.request.urlopen', return_value=mock):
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
        assert result[1]['trade_time'] == '2026-06-20 10:40:00'

    def test_handles_shanghai_code(self):
        mock = self._mock_response(tcode='sh600036', m5_data=[])
        with patch('tdx.urllib.request.urlopen', return_value=mock) as mock_open:
            from tdx import fetch_min5_kline
            fetch_min5_kline('600036', self.KLINE_URL, 200)
            assert 'sh600036' in mock_open.call_args[0][0].full_url

    def test_raises_tdx_connection_error_on_network_failure(self):
        mock = MagicMock()
        mock.read.side_effect = OSError("network error")
        mock.__enter__.return_value = mock
        mock.__exit__.return_value = False
        with patch('tdx.urllib.request.urlopen', return_value=mock):
            from tdx import fetch_min5_kline, TDXConnectionError
            with pytest.raises(TDXConnectionError):
                fetch_min5_kline('000001', self.KLINE_URL)

    def test_retry_on_connection_error(self):
        mock_fail = MagicMock()
        mock_fail.read.side_effect = OSError("transient")
        mock_fail.__enter__.return_value = mock_fail
        mock_fail.__exit__.return_value = False

        mock_ok = self._mock_response()

        with patch('tdx.urllib.request.urlopen', side_effect=[mock_fail, mock_ok]):
            from tdx import fetch_min5_kline
            result = fetch_min5_kline('000001', self.KLINE_URL, 200)
        assert len(result) == 2

    def test_raises_tdx_data_error_on_api_error(self):
        mock = self._mock_response(code=1, m5_data=[])
        with patch('tdx.urllib.request.urlopen', return_value=mock):
            from tdx import fetch_min5_kline, TDXDataError
            with pytest.raises(TDXDataError):
                fetch_min5_kline('000001', self.KLINE_URL)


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
