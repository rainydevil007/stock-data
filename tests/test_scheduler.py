import pytest
from unittest.mock import patch, MagicMock
from tdx import TDXConnectionError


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
                    TDXConnectionError("Connection error"),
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
