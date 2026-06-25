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
        assert result[0]['trade_date'] == '2026-06-01'  # oldest first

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
