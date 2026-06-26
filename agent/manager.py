"""Main orchestrator for all agent operations."""

import json
import logging
from datetime import datetime, date
from concurrent.futures import ThreadPoolExecutor

from agent.engine import call_llm, parse_response
from agent.account import buy, sell, update_current_prices

logger = logging.getLogger(__name__)

MAX_USER_INSTRUCTIONS = 5


class AgentManager:
    def __init__(self, models, config, db):
        self.models = models
        self.config = config
        self.db = db
        self._executor = ThreadPoolExecutor(max_workers=2)

    def on_daily_sync(self):
        self._executor.submit(self._process_all, "daily")

    def on_min5_sync(self):
        self._executor.submit(self._process_all, "min5")

    def on_daily_summary(self):
        self._executor.submit(self._process_summaries)

    def init_agent(self, agent_id: int):
        self._executor.submit(self._process_init, agent_id)

    def chat_message(self, agent_id: int, content: str):
        self._executor.submit(self._process_chat, agent_id, content)

    def _get_active_agents(self):
        agents = self.models.list_agents()
        return [a for a in agents if a.get("enabled")]

    def _build_style_prompt(self, agent: dict) -> str:
        return f"你是{agent['name']}，一位A股交易员。\n你的交易风格如下：\n{agent['style_hint']}"

    def _build_user_instructions(self, agent_id: int) -> str:
        msgs = self.models.get_recent_user_chats(agent_id, MAX_USER_INSTRUCTIONS)
        if not msgs:
            return ""
        lines = ["★ 用户对你的指示（最近的5条）："]
        for m in reversed(msgs):
            lines.append(f"  [{m['created_at'][:16]}] 用户说：{m['content']}")
        lines.append("请优先遵循用户指示，然后再根据你的交易风格做出判断。")
        return "\n".join(lines)

    def _process_init(self, agent_id: int):
        try:
            agent = self.models.get_agent(agent_id)
            if not agent:
                return
            acct = self.models.get_account(agent_id)
            codes = self.db.get_all_codes()
            daily_data = {}
            min5_data = {}
            for c in codes:
                code = c["code"]
                rows = self.db.get_daily_klines(code, 200)
                if rows:
                    daily_data[code] = rows
                rows5 = self.db.get_min5_klines(code, 200)
                if rows5:
                    min5_data[code] = rows5

            system_prompt = self._build_style_prompt(agent)
            user_prompt = (
                f"你刚刚被创建，获得了一个100万元的模拟账户。\n"
                f"账户状态：现金 {acct['cash']:.2f} 元，无持仓。\n\n"
                f"以下是全部关注标的的历史K线数据，请进行全面分析并决定初始建仓方案。\n\n"
                f"=== 日线数据（最近200根）===\n{daily_data}\n\n"
                f"=== 5分钟线数据（最近200根）===\n{min5_data}\n\n"
                f"请回复JSON格式：{{\"action\": \"buy\"/\"hold\", \"reason\": \"...\", "
                f"\"trades\": [{{\"code\":\"...\",\"name\":\"...\",\"direction\":\"buy\",\"quantity\":N}}], "
                f"\"analysis\": \"全面市场分析\"}}"
            )

            resp = call_llm(system_prompt, user_prompt, self.config)
            self._handle_decision(agent_id, resp)
        except Exception as e:
            logger.error(f"Agent {agent_id} init failed: {e}", exc_info=True)

    def _process_all(self, trigger: str):
        agents = self._get_active_agents()
        for agent in agents:
            try:
                self._process_one(agent["id"], trigger)
            except Exception as e:
                logger.error(f"Agent {agent['id']} on_{trigger}_sync failed: {e}", exc_info=True)

    def _process_one(self, agent_id: int, trigger: str):
        agent = self.models.get_agent(agent_id)
        if not agent:
            return

        codes = self.db.get_all_codes()
        instructions = self._build_user_instructions(agent_id)
        system_prompt = self._build_style_prompt(agent)

        if trigger == "daily":
            daily_data = {}
            min5_data = {}
            for c in codes:
                code = c["code"]
                rows = self.db.get_daily_klines(code, 20)
                if rows:
                    daily_data[code] = rows
                rows5 = self.db.get_min5_klines(code, 100)
                if rows5:
                    min5_data[code] = rows5

            acct = self.models.get_account(agent_id)
            positions = self.models.get_positions(agent_id)

            for k in daily_data.values():
                if k:
                    update_current_prices(self.models, agent_id,
                        [{"code": k[-1]["code"], "close": k[-1]["close"]}])

            user_prompt = (
                f"{instructions}\n\n"
                f"=== 账户状态 ===\n"
                f"总资产: {acct['total_asset']:.2f} | 现金: {acct['cash']:.2f}\n"
                f"持仓: {positions}\n\n"
                f"=== 最新日线数据（近20根）===\n{daily_data}\n\n"
                f"=== 上一个交易日5分钟线 ===\n{min5_data}\n\n"
                f"请判断是否调仓。回复JSON：{{\"action\":\"buy\"/\"sell\"/\"hold\", "
                f"\"reason\":\"...\", \"trades\":[...], \"analysis\":\"...\"}}"
            )
        elif trigger == "min5":
            new_data = {}
            for c in codes:
                code = c["code"]
                rows = self.db.get_min5_klines(code, 1)
                if rows:
                    new_data[code] = rows[-1]

            user_prompt = (
                f"{instructions}\n\n"
                f"=== 最新5分钟K线 ===\n{new_data}\n\n"
                f"基于最新一根K线，是否执行交易？\n"
                f"如需交易回复：{{\"action\":\"buy\"/\"sell\",\"code\":\"...\","
                f"\"name\":\"...\",\"direction\":\"buy\"/\"sell\",\"quantity\":N,\"reason\":\"...\"}}\n"
                f"无需交易仅回复：{{\"action\":\"hold\"}}"
            )
        else:
            return

        resp = call_llm(system_prompt, user_prompt, self.config)
        self._handle_decision(agent_id, resp, trigger_min5=(trigger == "min5"))

    def _handle_decision(self, agent_id: int, raw_response: str, trigger_min5: bool = False):
        parsed = parse_response(raw_response)
        if parsed is None:
            logger.warning(f"Agent {agent_id}: invalid response, skipping")
            return

        action = parsed.get("action", "hold")
        if action == "hold":
            return

        trades = parsed.get("trades", [])
        if not trades and action in ("buy", "sell"):
            trades = [{
                "code": parsed.get("code", ""),
                "name": parsed.get("name", ""),
                "direction": action,
                "quantity": parsed.get("quantity", 0),
            }]

        for t in trades:
            code = t.get("code", "")
            name = t.get("name", "")
            direction = t.get("direction", "")
            quantity = int(t.get("quantity", 0))
            if not code or quantity <= 0:
                continue

            rows = self.db.get_daily_klines(code, 1)
            if not rows:
                rows5 = self.db.get_min5_klines(code, 1)
                if not rows5:
                    logger.warning(f"No price data for {code}, skipping trade")
                    continue
                price = rows5[-1]["close"]
            else:
                price = rows[-1]["close"]

            reason = t.get("reason") or parsed.get("reason", "")

            if direction == "buy":
                buy(self.models, agent_id, code, name, quantity, price, reason)
            elif direction == "sell":
                sell(self.models, agent_id, code, quantity, price, reason)

        analysis = parsed.get("analysis", "")
        if analysis:
            self.models.add_chat(agent_id, "agent",
                f"【{'盘中' if trigger_min5 else '日线'}分析】{analysis}")

    def _process_summaries(self):
        agents = self._get_active_agents()
        today = date.today().isoformat()
        for agent in agents:
            try:
                self._process_summary_one(agent["id"], today)
            except Exception as e:
                logger.error(f"Summary for agent {agent['id']} failed: {e}", exc_info=True)

    def _process_summary_one(self, agent_id: int, summary_date: str):
        agent = self.models.get_agent(agent_id)
        if not agent:
            return

        acct = self.models.get_account(agent_id)
        positions = self.models.get_positions(agent_id)
        trades_today = self.models.get_trades_today(agent_id)

        summaries = self.models.get_summaries(agent_id, 1)
        prev_total = None
        if summaries:
            prev = json.loads(summaries[0]["content"])
            prev_total = prev.get("total_asset")

        daily_pnl = round(acct["total_asset"] - prev_total, 2) if prev_total else 0.0
        cumulative_pnl = round(acct["total_asset"] - 1000000.00, 2)

        codes = self.db.get_all_codes()
        daily_data = {}
        for c in codes:
            code = c["code"]
            rows = self.db.get_daily_klines(code, 20)
            if rows:
                daily_data[code] = rows

        system_prompt = self._build_style_prompt(agent)
        user_prompt = (
            f"=== 今日交易回顾 ===\n"
            f"{'今日无交易。' if not trades_today else trades_today}\n\n"
            f"=== 收盘账户状态 ===\n"
            f"总资产: {acct['total_asset']:.2f}\n"
            f"今日盈亏: {daily_pnl:.2f} | 累计盈亏: {cumulative_pnl:.2f}\n"
            f"可用现金: {acct['cash']:.2f}\n"
            f"持仓: {positions}\n\n"
            f"=== 今日盘面摘要 ===\n{daily_data}\n\n"
            f"请做详细复盘，回复JSON：{{\"daily_pnl\":...,\"cumulative_pnl\":...,"
            f"\"total_asset\":...,\"cash\":...,\"position_value\":...,"
            f"\"positions\":[...],\"trades_today\":[...],"
            f"\"review\":\"交易回顾\",\"mistakes\":[\"...\"],"
            f"\"outlook\":\"市场展望\",\"strategy_adjustment\":\"调整建议\"}}"
        )

        resp = call_llm(system_prompt, user_prompt, self.config)
        parsed = parse_response(resp)
        if parsed is None:
            logger.warning(f"Agent {agent_id}: summary parse failed, saving raw")
            self.models.save_summary(agent_id, summary_date, resp)
            return

        parsed["daily_pnl"] = daily_pnl
        parsed["cumulative_pnl"] = cumulative_pnl
        parsed["total_asset"] = acct["total_asset"]
        parsed["cash"] = acct["cash"]
        pos_value = sum(p["market_value"] for p in positions)
        parsed["position_value"] = pos_value

        self.models.save_summary(agent_id, summary_date, json.dumps(parsed, ensure_ascii=False))
        logger.info(f"Agent {agent_id} daily summary saved for {summary_date}")

    def _process_chat(self, agent_id: int, content: str):
        try:
            agent = self.models.get_agent(agent_id)
            if not agent:
                return
            system_prompt = self._build_style_prompt(agent)
            user_prompt = f"用户对你说：{content}\n\n请确认已收到并理解用户的指示，回复一句简短确认即可。不需要做任何交易操作。"
            resp = call_llm(system_prompt, user_prompt, self.config)
            self.models.add_chat(agent_id, "agent", resp)
        except Exception as e:
            logger.error(f"Chat processing failed for agent {agent_id}: {e}", exc_info=True)
