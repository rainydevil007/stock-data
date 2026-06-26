"""Tests for agent/models.py"""

from db import Database
from agent.models import AgentModels


class TestAgentModels:
    def setup_method(self):
        self.db = Database(":memory:")
        self.db.init_tables()
        self.m = AgentModels(self.db)

    def test_add_and_get_agent(self):
        aid = self.m.add_agent("测试Agent", "保守风格提示词")
        assert aid > 0
        agent = self.m.get_agent(aid)
        assert agent["name"] == "测试Agent"
        assert agent["style_hint"] == "保守风格提示词"

    def test_add_agent_creates_account(self):
        aid = self.m.add_agent("测试", "风格")
        acct = self.m.get_account(aid)
        assert acct is not None
        assert acct["total_asset"] == 1000000.00
        assert acct["cash"] == 1000000.00

    def test_list_agents(self):
        self.m.add_agent("A", "风格1")
        self.m.add_agent("B", "风格2")
        agents = self.m.list_agents()
        assert len(agents) == 2

    def test_delete_agent_cascades(self):
        aid = self.m.add_agent("测试", "风格")
        self.m.add_trade(aid, "000001", "平安", "buy", 10.0, 100, 1000.0, "测试")
        self.m.add_chat(aid, "user", "测试消息")
        self.m.save_summary(aid, "2026-06-26", '{"test":1}')
        self.m.delete_agent(aid)
        assert self.m.get_agent(aid) is None
        assert self.m.get_trades(aid) == []
        assert self.m.get_chats(aid) == []
        assert self.m.get_summaries(aid) == []

    def test_update_style_hint(self):
        aid = self.m.add_agent("测试", "旧风格")
        self.m.update_style_hint(aid, "新风格")
        agent = self.m.get_agent(aid)
        assert agent["style_hint"] == "新风格"

    def test_set_enabled(self):
        aid = self.m.add_agent("测试", "风格")
        self.m.set_enabled(aid, False)
        assert self.m.get_agent(aid)["enabled"] == 0
        self.m.set_enabled(aid, True)
        assert self.m.get_agent(aid)["enabled"] == 1

    def test_account_operations(self):
        aid = self.m.add_agent("测试", "风格")
        self.m.update_account(aid, 900000.0, 500000.0)
        acct = self.m.get_account(aid)
        assert acct["total_asset"] == 900000.0
        assert acct["cash"] == 500000.0

    def test_position_ops(self):
        aid = self.m.add_agent("测试", "风格")
        self.m.upsert_position(aid, "600519", "茅台", 100, 1500.0, 1550.0)
        pos = self.m.get_position(aid, "600519")
        assert pos["quantity"] == 100
        assert pos["avg_cost"] == 1500.0
        positions = self.m.get_positions(aid)
        assert len(positions) == 1
        self.m.delete_position(aid, "600519")
        assert self.m.get_position(aid, "600519") is None

    def test_trade_records(self):
        aid = self.m.add_agent("测试", "风格")
        self.m.add_trade(aid, "000001", "平安", "buy", 10.0, 100, 1000.0, "测试买入")
        trades = self.m.get_trades(aid)
        assert len(trades) == 1
        assert trades[0]["direction"] == "buy"
        assert trades[0]["amount"] == 1000.0
        trades_today = self.m.get_trades_today(aid)
        assert len(trades_today) == 1

    def test_chat_ops(self):
        aid = self.m.add_agent("测试", "风格")
        self.m.add_chat(aid, "user", "你好")
        self.m.add_chat(aid, "agent", "回复")
        chats = self.m.get_chats(aid)
        assert len(chats) == 2
        recent = self.m.get_recent_user_chats(aid)
        assert len(recent) == 1
        assert recent[0]["role"] == "user"

    def test_summary_ops(self):
        aid = self.m.add_agent("测试", "风格")
        self.m.save_summary(aid, "2026-06-26", '{"test": 1}')
        self.m.save_summary(aid, "2026-06-26", '{"test": 2}')  # replace
        summaries = self.m.get_summaries(aid)
        assert len(summaries) == 1
        assert '"test": 2' in summaries[0]["content"]
