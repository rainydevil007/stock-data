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

    def test_retry_on_transient_exception(self):
        import pandas as pd
        mock_df = pd.DataFrame({
            'date': ['2026-06-20'],
            'open': [10.0], 'close': [10.5], 'high': [11.0], 'low': [9.5],
            'volume': [1e6],
        })

        with patch('tdx.TdxDailyBarReader') as MockReader:
            instance = MockReader.return_value
            instance.get_df.side_effect = [PermissionError("transient"), mock_df]
            from tdx import fetch_daily_kline
            result = fetch_daily_kline('000001', 'C:\\tdx\\export', 200)

        assert len(result) == 1
        assert result[0]['code'] == '000001'
        assert instance.get_df.call_count == 2

    def test_no_retry_on_tdx_data_error(self):
        with patch('tdx.TdxDailyBarReader') as MockReader:
            instance = MockReader.return_value
            instance.get_df.side_effect = FileNotFoundError()
            from tdx import fetch_daily_kline, TDXDataError
            with pytest.raises(TDXDataError):
                fetch_daily_kline('000001', 'C:\\tdx\\export')
            assert instance.get_df.call_count == 1


class TestFetchMin5Kline:
    def test_returns_formatted_kline_list(self):
        mock_api = MagicMock()
        mock_api.get_security_bars.return_value = [
            {'year': 2026, 'month': 6, 'day': 20, 'hour': 10, 'minute': 35,
             'open': 10.0, 'close': 10.5, 'high': 11.0, 'low': 9.5, 'vol': 100000.0},
            {'year': 2026, 'month': 6, 'day': 20, 'hour': 10, 'minute': 40,
             'open': 10.5, 'close': 10.8, 'high': 11.5, 'low': 10.0, 'vol': 200000.0},
        ]

        with patch('tdx.TdxHq_API') as MockAPI:
            MockAPI.return_value.__enter__.return_value = mock_api
            MockAPI.return_value.__exit__.return_value = False
            from tdx import fetch_min5_kline
            result = fetch_min5_kline('000001', '127.0.0.1', 7709, 200)

        assert len(result) == 2
        assert result[0]['code'] == '000001'
        assert result[0]['open'] == 10.0
        assert result[0]['close'] == 10.5
        assert result[0]['high'] == 11.0
        assert result[0]['low'] == 9.5
        assert result[0]['volume'] == 100000.0
        assert '10:35' in result[0]['trade_time']  # 103500 = 10:35:00

        assert result[1]['code'] == '000001'
        assert result[1]['open'] == 10.5
        assert result[1]['close'] == 10.8
        assert result[1]['high'] == 11.5
        assert result[1]['low'] == 10.0
        assert result[1]['volume'] == 200000.0
        assert result[1]['trade_time'] == '2026-06-20 10:40:00'

    def test_raises_tdx_connection_error_on_failure(self):
        with patch('tdx.TdxHq_API') as MockAPI:
            MockAPI.return_value.__enter__.side_effect = ConnectionRefusedError()
            from tdx import fetch_min5_kline, TDXConnectionError
            with pytest.raises(TDXConnectionError):
                fetch_min5_kline('000001', '127.0.0.1', 7709)

    def test_retry_on_connection_error(self):
        mock_api = MagicMock()
        mock_api.get_security_bars.side_effect = [
            ConnectionError("transient"),
            [{'year': 2026, 'month': 6, 'day': 20, 'hour': 10, 'minute': 35,
              'open': 10.0, 'close': 10.5, 'high': 11.0, 'low': 9.5, 'vol': 100000.0}],
        ]

        with patch('tdx.TdxHq_API') as MockAPI:
            MockAPI.return_value.__enter__.return_value = mock_api
            MockAPI.return_value.__exit__.return_value = False
            from tdx import fetch_min5_kline
            result = fetch_min5_kline('000001', '127.0.0.1', 7709, 200)

        assert len(result) == 1
        assert result[0]['code'] == '000001'
        assert result[0]['open'] == 10.0
        assert mock_api.get_security_bars.call_count == 2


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
