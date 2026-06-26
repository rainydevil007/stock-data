"""Tests for agent/engine.py — response parsing only (no real API calls)."""

from agent.engine import parse_response


class TestParseResponse:
    def test_code_block_json(self):
        r = parse_response("```json\n{\"action\":\"buy\",\"reason\":\"测试\"}\n```")
        assert r == {"action": "buy", "reason": "测试"}

    def test_code_block_no_lang(self):
        r = parse_response("```\n{\"action\":\"hold\"}\n```")
        assert r == {"action": "hold"}

    def test_bare_json_in_text(self):
        r = parse_response("根据分析，{\"action\":\"sell\",\"reason\":\"止盈\"}，决定卖出。")
        assert r == {"action": "sell", "reason": "止盈"}

    def test_json_with_trades(self):
        text = """{
            "action": "buy",
            "reason": "放量突破",
            "trades": [
                {"code": "600519", "name": "茅台", "direction": "buy", "quantity": 100}
            ]
        }"""
        r = parse_response(text)
        assert r["action"] == "buy"
        assert len(r["trades"]) == 1
        assert r["trades"][0]["code"] == "600519"

    def test_no_json_returns_none(self):
        r = parse_response("今天市场走势不明朗，继续观望。")
        assert r is None

    def test_invalid_json_returns_none(self):
        r = parse_response("{\"action\": \"buy\", missing}")
        assert r is None

    def test_empty_response(self):
        r = parse_response("")
        assert r is None
