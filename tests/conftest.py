import pytest
import sqlite3
import tempfile
import os


@pytest.fixture
def db_path():
    """Temporary database file path."""
    fd, path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    yield path
    os.unlink(path)


@pytest.fixture
def db(db_path):
    """Database instance with initialized tables."""
    from db import Database
    database = Database(db_path)
    database.init_tables()
    return database


@pytest.fixture
def test_config():
    """Minimal config dict for testing."""
    return {
        'tdx': {
            'data_path': 'C:\\test\\tdx\\export',
            'tcp_host': '127.0.0.1',
            'tcp_port': 7709,
            'timeout': 5,
        },
        'database': {'path': ':memory:'},
        'scheduler': {
            'daily_sync_time': '16:00',
            'min5_start': '09:25',
            'min5_end': '15:05',
            'min5_interval': 5,
        },
        'retry': {
            'max_attempts': 3,
            'intervals': [1, 2, 3],
        },
    }
