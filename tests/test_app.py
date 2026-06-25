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
