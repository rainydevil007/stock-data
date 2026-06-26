"""Tests for agent/account.py"""

from db import Database
from agent.models import AgentModels
from agent.account import buy, sell


class TestAccount:
    def setup_method(self):
        self.db = Database(":memory:")
        self.db.init_tables()
        self.m = AgentModels(self.db)
        self.aid = self.m.add_agent("测试", "风格")

    def test_buy_reduces_cash(self):
        ok = buy(self.m, self.aid, "600519", "茅台", 100, 1500.0, "买入")
        assert ok
        acct = self.m.get_account(self.aid)
        assert acct["cash"] == 1000000.0 - 150000.0

    def test_buy_creates_position(self):
        buy(self.m, self.aid, "600519", "茅台", 100, 1500.0, "买入")
        pos = self.m.get_position(self.aid, "600519")
        assert pos["quantity"] == 100
        assert pos["avg_cost"] == 1500.0

    def test_buy_merge_position(self):
        buy(self.m, self.aid, "600519", "茅台", 100, 1500.0, "买入")
        buy(self.m, self.aid, "600519", "茅台", 50, 1600.0, "加仓")
        pos = self.m.get_position(self.aid, "600519")
        assert pos["quantity"] == 150
        expected_cost = (1500 * 100 + 1600 * 50) / 150
        assert abs(pos["avg_cost"] - expected_cost) < 0.01

    def test_buy_insufficient_cash(self):
        ok = buy(self.m, self.aid, "600519", "茅台", 1000000, 100.0, "不可能")
        assert not ok
        assert self.m.get_position(self.aid, "600519") is None

    def test_sell_partial(self):
        buy(self.m, self.aid, "600519", "茅台", 100, 1500.0, "买入")
        ok = sell(self.m, self.aid, "600519", 30, 1600.0, "部分卖出")
        assert ok
        pos = self.m.get_position(self.aid, "600519")
        assert pos["quantity"] == 70
        assert pos["avg_cost"] == 1500.0
        acct = self.m.get_account(self.aid)
        expected_cash = 1000000.0 - 150000.0 + (30 * 1600.0)
        assert abs(acct["cash"] - expected_cash) < 0.01

    def test_sell_all(self):
        buy(self.m, self.aid, "600519", "茅台", 100, 1500.0, "买入")
        ok = sell(self.m, self.aid, "600519", 100, 1700.0, "清仓")
        assert ok
        assert self.m.get_position(self.aid, "600519") is None

    def test_sell_not_held(self):
        ok = sell(self.m, self.aid, "600519", 100, 1500.0, "无持仓")
        assert not ok

    def test_sell_exceed_quantity(self):
        buy(self.m, self.aid, "600519", "茅台", 50, 1500.0, "买入")
        ok = sell(self.m, self.aid, "600519", 100, 1600.0, "超量卖出")
        assert not ok
        pos = self.m.get_position(self.aid, "600519")
        assert pos["quantity"] == 50  # unchanged

    def test_total_asset_tracks(self):
        buy(self.m, self.aid, "600519", "茅台", 100, 100.0, "买入")
        acct = self.m.get_account(self.aid)
        expected = (1000000.0 - 10000.0) + (100 * 100.0)
        assert abs(acct["total_asset"] - expected) < 0.01

    def test_multiple_positions(self):
        buy(self.m, self.aid, "600519", "茅台", 100, 100.0, "买入")
        buy(self.m, self.aid, "000001", "平安", 200, 50.0, "买入")
        positions = self.m.get_positions(self.aid)
        assert len(positions) == 2
        acct = self.m.get_account(self.aid)
        expected = (1000000.0 - 100*100 - 200*50) + (100*100 + 200*50)
        assert abs(acct["total_asset"] - expected) < 0.01
