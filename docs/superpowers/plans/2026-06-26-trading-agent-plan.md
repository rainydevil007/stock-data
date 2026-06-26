# LLM 驱动交易员 Agent 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有本地股票数据维护系统上，新增多个 LLM 驱动的交易员 Agent，支持独立模拟账户、日线/5分线驱动交易决策、用户对话干预、每日自动复盘。

**Architecture:** 现有项目新增 `agent/` 包（models/engine/account/manager），调度器同步完成后通过线程池异步触发 Agent 分析，Web UI 新增 Agent 管理页面 + 聊天面板，LLM 调用 DeepSeek API（OpenAI 兼容格式）。

**Tech Stack:** Python 3.10+, Flask, SQLite, APScheduler, OpenAI SDK (DeepSeek API 兼容), concurrent.futures

## Global Constraints

- 沿用 SQLite，新增 6 张表（agent_configs, agent_accounts, agent_positions, trade_records, daily_summaries, agent_chat）
- 全部 LLM 调用异步执行（ThreadPoolExecutor），不阻塞主进程
- DISC 推送策略：初始化全面 → 日线 20 根 + 上一个交易日 5 分线 → 盘中仅最新一根 5 分线
- 用户最近 5 条指示注入 Prompt 头部
- Token 节俭：盘中无交易时不写数据库、不带账户状态
- Web UI 中文（简体）
- DeepSeek API 通过 openai SDK 调用（base_url = https://api.deepseek.com/v1）

---

## File Structure（新增/修改）

```
stockdata/
├── agent/                          # ★ 新增包
│   ├── __init__.py
│   ├── models.py                   # 6 张表的增删改查
│   ├── engine.py                   # LLM 调用 + 响应解析
│   ├── account.py                  # 模拟账户运算
│   └── manager.py                  # 主编排器
├── agent/__init__.py
├── db.py                           # [修改] init_tables() 新建 6 张表
├── app.py                          # [修改] 注册 blueprint，新增路由
├── config.yaml                     # [修改] 新增 llm: 配置段
├── scheduler.py                    # [修改] sync_daily/min5 追加 trigger，新增复盘任务
├── requirements.txt               # [修改] 新增 openai 依赖
├── tests/
│   ├── test_agent_models.py        # ★ 新增
│   ├── test_agent_engine.py        # ★ 新增
│   ├── test_agent_account.py       # ★ 新增
│   ├── test_agent_manager.py       # ★ 新增
│   └── conftest.py                 # [修改] 新增 Agent DB fixtures
├── templates/
│   ├── agents/                     # ★ 新增目录
│   │   ├── list.html
│   │   ├── detail.html
│   │   └── edit.html
│   ├── settings.html               # ★ 新增
│   └── base.html                   # [修改] 导航栏加 Agent 入口
└── static/                          # [修改] style.css 补充 Agent UI 样式
```

---

## Task 1: 数据库迁移 — 新增 6 张表

**修改文件:** `db.py`

### 步骤

**1.1 在 `init_tables()` 末尾追加 6 张表的建表 SQL**

```python
# 在 init_tables() 末尾，最后一条 conn.commit() 之前追加
conn.executescript("""
    CREATE TABLE IF NOT EXISTS agent_configs (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL,
        style_hint  TEXT NOT NULL,
        enabled     INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS agent_accounts (
        agent_id    INTEGER PRIMARY KEY,
        total_asset REAL NOT NULL DEFAULT 1000000.00,
        cash        REAL NOT NULL DEFAULT 1000000.00,
        created_at  TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
        FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
    );

    CREATE TABLE IF NOT EXISTS agent_positions (
        agent_id      INTEGER NOT NULL,
        code          TEXT NOT NULL,
        name          TEXT NOT NULL,
        quantity      INTEGER NOT NULL,
        avg_cost      REAL NOT NULL,
        current_price REAL NOT NULL DEFAULT 0,
        market_value  REAL GENERATED ALWAYS AS (quantity * current_price) STORED,
        updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (agent_id, code),
        FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
    );

    CREATE TABLE IF NOT EXISTS trade_records (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        agent_id    INTEGER NOT NULL,
        code        TEXT NOT NULL,
        name        TEXT NOT NULL,
        direction   TEXT NOT NULL,
        price       REAL NOT NULL,
        quantity    INTEGER NOT NULL,
        amount      REAL NOT NULL,
        trade_time  TEXT NOT NULL,
        reason      TEXT NOT NULL,
        FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
    );

    CREATE TABLE IF NOT EXISTS daily_summaries (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        agent_id     INTEGER NOT NULL,
        summary_date TEXT NOT NULL,
        content      TEXT NOT NULL,
        created_at   TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(agent_id, summary_date),
        FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
    );

    CREATE TABLE IF NOT EXISTS agent_chat (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        agent_id    INTEGER NOT NULL,
        role        TEXT NOT NULL,
        content     TEXT NOT NULL,
        created_at  TEXT NOT NULL DEFAULT (datetime('now')),
        FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
    );
""")
```

**1.2 验证**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -c "
from db import Database
db = Database(':memory:')
db.init_tables()
# 检查表是否存在
tables = db._execute(\"SELECT name FROM sqlite_master WHERE type='table'\")
names = [t['name'] for t in tables]
for t in ['agent_configs','agent_accounts','agent_positions','trade_records','daily_summaries','agent_chat']:
    assert t in names, f'{t} missing'
print('All 6 tables created OK')
"
```

**1.3 Commit**

```bash
git add db.py
git commit -m "feat: add 6 agent-related tables to database schema"
```

---

## Task 2: `agent/models.py` — 数据层

**创建文件:** `agent/__init__.py`（空文件）、`agent/models.py`

`agent/__init__.py` — 空文件。

`agent/models.py` — 提供全部 6 张表的增删改查，直接接收 `Database` 实例，复用其 `_execute`/`_execute_write`/`_executemany_write` 方法。

### 步骤

**2.1 编写 `agent/models.py`**

完整代码如下：

```python
"""Database operations for agent-related tables."""

from datetime import date
from db import Database


class AgentModels:
    """Reuses Database's internal _execute / _execute_write methods."""

    def __init__(self, db: Database):
        self._db = db

    # ── Agent Config ────────────────────────────────────────────

    def add_agent(self, name: str, style_hint: str) -> int:
        cur = self._db._execute_write(
            "INSERT INTO agent_configs (name, style_hint) VALUES (?, ?)",
            (name, style_hint),
        )
        # 取刚插入的 id
        rows = self._db._execute(
            "SELECT id FROM agent_configs ORDER BY id DESC LIMIT 1"
        )
        agent_id = rows[0]["id"]
        # 同时创建模拟账户
        self._db._execute_write(
            "INSERT INTO agent_accounts (agent_id, total_asset, cash) VALUES (?, 1000000.00, 1000000.00)",
            (agent_id,),
        )
        return agent_id

    def delete_agent(self, agent_id: int):
        self._db._execute_write("DELETE FROM agent_chat WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM daily_summaries WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM trade_records WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM agent_positions WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM agent_accounts WHERE agent_id = ?", (agent_id,))
        self._db._execute_write("DELETE FROM agent_configs WHERE id = ?", (agent_id,))

    def get_agent(self, agent_id: int) -> dict | None:
        rows = self._db._execute(
            "SELECT * FROM agent_configs WHERE id = ?", (agent_id,)
        )
        return rows[0] if rows else None

    def list_agents(self) -> list[dict]:
        return self._db._execute(
            """SELECT c.*, a.total_asset, a.cash
               FROM agent_configs c
               LEFT JOIN agent_accounts a ON a.agent_id = c.id
               ORDER BY c.id"""
        )

    def update_style_hint(self, agent_id: int, style_hint: str):
        self._db._execute_write(
            "UPDATE agent_configs SET style_hint = ?, updated_at = datetime('now') WHERE id = ?",
            (style_hint, agent_id),
        )

    def set_enabled(self, agent_id: int, enabled: bool):
        self._db._execute_write(
            "UPDATE agent_configs SET enabled = ? WHERE id = ?",
            (1 if enabled else 0, agent_id),
        )

    # ── Account ─────────────────────────────────────────────────

    def get_account(self, agent_id: int) -> dict | None:
        rows = self._db._execute(
            "SELECT * FROM agent_accounts WHERE agent_id = ?", (agent_id,)
        )
        return rows[0] if rows else None

    def update_account(self, agent_id: int, total_asset: float, cash: float):
        self._db._execute_write(
            """UPDATE agent_accounts
               SET total_asset = ?, cash = ?, updated_at = datetime('now')
               WHERE agent_id = ?""",
            (total_asset, cash, agent_id),
        )

    # ── Positions ───────────────────────────────────────────────

    def get_positions(self, agent_id: int) -> list[dict]:
        return self._db._execute(
            "SELECT * FROM agent_positions WHERE agent_id = ? ORDER BY code",
            (agent_id,),
        )

    def get_position(self, agent_id: int, code: str) -> dict | None:
        rows = self._db._execute(
            "SELECT * FROM agent_positions WHERE agent_id = ? AND code = ?",
            (agent_id, code),
        )
        return rows[0] if rows else None

    def upsert_position(self, agent_id: int, code: str, name: str,
                        quantity: int, avg_cost: float, current_price: float):
        self._db._execute_write(
            """INSERT OR REPLACE INTO agent_positions
               (agent_id, code, name, quantity, avg_cost, current_price, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, datetime('now'))""",
            (agent_id, code, name, quantity, avg_cost, current_price),
        )

    def delete_position(self, agent_id: int, code: str):
        self._db._execute_write(
            "DELETE FROM agent_positions WHERE agent_id = ? AND code = ?",
            (agent_id, code),
        )

    # ── Trade Records ───────────────────────────────────────────

    def add_trade(self, agent_id: int, code: str, name: str,
                  direction: str, price: float, quantity: int,
                  amount: float, reason: str):
        self._db._execute_write(
            """INSERT INTO trade_records
               (agent_id, code, name, direction, price, quantity, amount, trade_time, reason)
               VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), ?)""",
            (agent_id, code, name, direction, price, quantity, amount, reason),
        )

    def get_trades(self, agent_id: int, limit: int = 50, offset: int = 0) -> list[dict]:
        return self._db._execute(
            """SELECT * FROM trade_records
               WHERE agent_id = ?
               ORDER BY trade_time DESC
               LIMIT ? OFFSET ?""",
            (agent_id, limit, offset),
        )

    def get_trades_today(self, agent_id: int) -> list[dict]:
        today = date.today().isoformat()
        return self._db._execute(
            """SELECT * FROM trade_records
               WHERE agent_id = ? AND trade_time >= ?
               ORDER BY trade_time DESC""",
            (agent_id, today),
        )

    # ── Daily Summaries ─────────────────────────────────────────

    def save_summary(self, agent_id: int, summary_date: str, content: str):
        self._db._execute_write(
            """INSERT OR REPLACE INTO daily_summaries
               (agent_id, summary_date, content)
               VALUES (?, ?, ?)""",
            (agent_id, summary_date, content),
        )

    def get_summaries(self, agent_id: int, limit: int = 20) -> list[dict]:
        return self._db._execute(
            """SELECT * FROM daily_summaries
               WHERE agent_id = ?
               ORDER BY summary_date DESC
               LIMIT ?""",
            (agent_id, limit),
        )

    # ── Chat ────────────────────────────────────────────────────

    def add_chat(self, agent_id: int, role: str, content: str):
        self._db._execute_write(
            "INSERT INTO agent_chat (agent_id, role, content) VALUES (?, ?, ?)",
            (agent_id, role, content),
        )

    def get_chats(self, agent_id: int, limit: int = 50) -> list[dict]:
        return self._db._execute(
            """SELECT * FROM agent_chat
               WHERE agent_id = ?
               ORDER BY id DESC
               LIMIT ?""",
            (agent_id, limit),
        )

    def get_recent_user_chats(self, agent_id: int, limit: int = 5) -> list[dict]:
        """获取最近 N 条用户发出的消息（用于注入 Prompt）。"""
        return self._db._execute(
            """SELECT * FROM agent_chat
               WHERE agent_id = ? AND role = 'user'
               ORDER BY id DESC
               LIMIT ?""",
            (agent_id, limit),
        )
```

**2.2 验证**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -c "
from db import Database
from agent.models import AgentModels
db = Database(':memory:')
db.init_tables()
m = AgentModels(db)
agent_id = m.add_agent('测试Agent', '稳健型')
assert agent_id > 0
acct = m.get_account(agent_id)
assert acct['total_asset'] == 1000000.0
print('AgentModels OK')
"
```

**2.3 Commit**

```bash
git add agent/__init__.py agent/models.py
git commit -m "feat: add AgentModels with CRUD for all 6 agent tables"
```

---

## Task 3: `agent/engine.py` — LLM 调用与响应解析

**创建文件:** `agent/engine.py`

### 步骤

**3.1 安装依赖**

```bash
pip install openai --break-system-packages
```

**3.2 更新 `requirements.txt`**

追加一行 `openai>=1.0`。

**3.3 编写 `agent/engine.py`**

```python
"""LLM engine: call DeepSeek API, parse JSON response."""

import json
import re
import logging

from openai import OpenAI

logger = logging.getLogger(__name__)


def _build_client(config: dict) -> OpenAI:
    llm_cfg = config.get("llm", {})
    return OpenAI(
        api_key=llm_cfg.get("api_key", ""),
        base_url=llm_cfg.get("base_url", "https://api.deepseek.com/v1"),
    )


def call_llm(system_prompt: str, user_prompt: str, config: dict) -> str:
    """Call DeepSeek API and return raw text response."""
    client = _build_client(config)
    llm_cfg = config.get("llm", {})
    model = llm_cfg.get("model", "deepseek-chat")
    temperature = llm_cfg.get("temperature", 0.3)

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        timeout=30,
    )
    return resp.choices[0].message.content or ""


def parse_response(text: str) -> dict:
    """Extract JSON dict from LLM response.
    
    Handles ```json ... ``` blocks and bare JSON objects.
    Returns None if parsing fails.
    """
    # Try to extract from markdown code block first
    m = re.search(r"```(?:json)?\s*\n?(.*?)```", text, re.DOTALL)
    if m:
        text = m.group(1).strip()

    # Try bare JSON object
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        logger.warning("No JSON object found in LLM response")
        return None

    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        logger.warning(f"Failed to parse JSON from LLM: {e}")
        logger.debug(f"Raw response: {text[:500]}")
        return None
```

**3.4 验证（Mock 测试——不调真实 API）**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -c "
from agent.engine import parse_response

# Test code block
r = parse_response('\`\`\`json\n{\"action\":\"buy\"}\n\`\`\`')
assert r == {'action': 'buy'}, f'Got {r}'

# Test bare JSON
r = parse_response('根据分析，我决定 {\"action\":\"hold\",\"reason\":\"观望\"}')
assert r == {'action': 'hold', 'reason': '观望'}, f'Got {r}'

# Test invalid
r = parse_response('没有JSON')
assert r is None

print('parse_response OK')
"
```

**3.5 Commit**

```bash
git add agent/engine.py requirements.txt
git commit -m "feat: add LLM engine with DeepSeek API call + response parsing"
```

---

## Task 4: `agent/account.py` — 模拟账户运算

**创建文件:** `agent/account.py`

### 步骤

**4.1 编写 `agent/account.py`**

```python
"""Simulated account operations: buy, sell, calc."""

import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def buy(models, agent_id: int, code: str, name: str,
        quantity: int, price: float, reason: str) -> bool:
    """Execute a buy order for an agent.
    
    Returns True if trade executed, False if validation fails.
    """
    acct = models.get_account(agent_id)
    if acct is None:
        logger.error(f"Agent {agent_id} has no account")
        return False

    amount = round(quantity * price, 2)
    if amount > acct["cash"]:
        logger.warning(
            f"Buy rejected: {code} x{quantity} = {amount}, "
            f"cash={acct['cash']:.2f}"
        )
        return False

    # Update cash
    new_cash = round(acct["cash"] - amount, 2)

    # Update position (merge with existing if any)
    existing = models.get_position(agent_id, code)
    if existing:
        total_qty = existing["quantity"] + quantity
        # Weighted average cost
        total_cost = existing["avg_cost"] * existing["quantity"] + price * quantity
        new_avg_cost = round(total_cost / total_qty, 4)
        models.upsert_position(agent_id, code, name,
                               total_qty, new_avg_cost, price)
    else:
        models.upsert_position(agent_id, code, name,
                               quantity, price, price)

    # Recalc total asset
    total_asset = _calc_total_asset(models, agent_id, new_cash)

    models.update_account(agent_id, total_asset, new_cash)

    # Record trade
    models.add_trade(agent_id, code, name, "buy", price,
                     quantity, amount, reason)
    logger.info(f"Agent {agent_id} BUY {code} x{quantity} @ {price}: {reason}")
    return True


def sell(models, agent_id: int, code: str, quantity: int,
         price: float, reason: str) -> bool:
    """Execute a sell order for an agent.
    
    Returns True if trade executed, False if validation fails.
    """
    existing = models.get_position(agent_id, code)
    if existing is None:
        logger.warning(f"Sell rejected: {code} not held by agent {agent_id}")
        return False

    if quantity > existing["quantity"]:
        logger.warning(
            f"Sell rejected: {code} sell {quantity} > held {existing['quantity']}"
        )
        return False

    acct = models.get_account(agent_id)
    amount = round(quantity * price, 2)
    new_cash = round(acct["cash"] + amount, 2)

    remaining = existing["quantity"] - quantity
    if remaining == 0:
        models.delete_position(agent_id, code)
    else:
        # avg_cost stays the same
        models.upsert_position(agent_id, code, existing["name"],
                               remaining, existing["avg_cost"], price)

    total_asset = _calc_total_asset(models, agent_id, new_cash)
    models.update_account(agent_id, total_asset, new_cash)

    models.add_trade(agent_id, code, existing["name"], "sell", price,
                     quantity, amount, reason)
    logger.info(f"Agent {agent_id} SELL {code} x{quantity} @ {price}: {reason}")
    return True


def _calc_total_asset(models, agent_id: int, cash: float) -> float:
    """Calculate total asset = cash + sum(market_value of all positions)."""
    positions = models.get_positions(agent_id)
    pos_value = sum(p["market_value"] for p in positions)
    return round(cash + pos_value, 2)


def update_current_prices(models, agent_id: int, klines: list[dict]):
    """Update current_price of all positions based on latest K-line data.
    
    klines: list of dicts with 'code' and 'close' fields.
    """
    for k in klines:
        pos = models.get_position(agent_id, k["code"])
        if pos:
            models.upsert_position(
                agent_id, k["code"], pos["name"],
                pos["quantity"], pos["avg_cost"], float(k["close"]),
            )
    # Recalc total asset with new prices
    acct = models.get_account(agent_id)
    total_asset = _calc_total_asset(models, agent_id, acct["cash"])
    models.update_account(agent_id, total_asset, acct["cash"])
```

**4.2 验证**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -c "
from db import Database
from agent.models import AgentModels
from agent.account import buy, sell
db = Database(':memory:')
db.init_tables()
m = AgentModels(db)
aid = m.add_agent('测试', '风格')

# Buy
ok = buy(m, aid, '600519', '茅台', 100, 1500.00, '测试买入')
assert ok, 'buy failed'
pos = m.get_position(aid, '600519')
assert pos['quantity'] == 100
assert pos['avg_cost'] == 1500.0

# Buy more (merge)
ok = buy(m, aid, '600519', '茅台', 50, 1600.00, '加仓')
assert ok
pos = m.get_position(aid, '600519')
assert pos['quantity'] == 150
assert 1533.33 < pos['avg_cost'] < 1533.34  # (1500*100+1600*50)/150

# Sell partial
ok = sell(m, aid, '600519', 50, 1650.00, '部分止盈')
assert ok
pos = m.get_position(aid, '600519')
assert pos['quantity'] == 100

# Sell all
ok = sell(m, aid, '600519', 100, 1700.00, '清仓')
assert ok
pos = m.get_position(aid, '600519')
assert pos is None
print('account buy/sell OK')
"
```

**4.3 Commit**

```bash
git add agent/account.py
git commit -m "feat: add simulated account operations (buy/sell/price update)"
```

---

## Task 5: `agent/manager.py` — 主编排器

**创建文件:** `agent/manager.py`

### 步骤

**5.1 编写 `agent/manager.py`**

```python
"""Main orchestrator for all agent operations."""

import logging
from datetime import datetime, date
from concurrent.futures import ThreadPoolExecutor

from agent.engine import call_llm, parse_response
from agent.account import buy, sell, update_current_prices

logger = logging.getLogger(__name__)

# Maximum user instructions injected into prompt
MAX_USER_INSTRUCTIONS = 5


class AgentManager:
    def __init__(self, models, config, db):
        self.models = models
        self.config = config
        self.db = db  # raw Database instance for querying kline data
        self._executor = ThreadPoolExecutor(max_workers=2)

    # ── Public API (called by scheduler or web routes) ──────────

    def on_daily_sync(self):
        """Triggered after daily sync completes (16:00)."""
        self._executor.submit(self._process_all, "daily")

    def on_min5_sync(self):
        """Triggered after each 5-min sync completes."""
        self._executor.submit(self._process_all, "min5")

    def on_daily_summary(self):
        """Triggered at 16:01 for end-of-day review."""
        self._executor.submit(self._process_summaries)

    def init_agent(self, agent_id: int):
        """Initialize a newly created agent with full data analysis."""
        self._executor.submit(self._process_init, agent_id)

    def chat_message(self, agent_id: int, content: str):
        """Handle a user chat message to an agent."""
        self._executor.submit(self._process_chat, agent_id, content)

    # ── Internal: per-agent processing ──────────────────────────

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

            # Get all codes from watchlist
            codes = self.db.get_all_codes()

            # Fetch 200 daily + all 5-min data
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
            # 20 daily klines + last trading day's 5-min klines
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

            # Update current prices
            for k in daily_data.values():
                if k:
                    update_current_prices(self.models, agent_id, [{"code": k[-1]["code"], "close": k[-1]["close"]}])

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
            # Only the latest 5-min kline per code, NO account state
            new_data = {}
            for c in codes:
                code = c["code"]
                rows = self.db.get_min5_klines(code, 1)
                if rows:
                    new_data[code] = rows[-1]  # latest row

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
            return  # no action, no logging for min5 hold (DEBUG level in caller)

        trades = parsed.get("trades", [])
        # For min5 trigger, the response may have single trade fields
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

            # Get latest price from DB
            rows = self.db.get_daily_klines(code, 1)
            if not rows:
                # Try min5 kline as fallback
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

        # Save agent's analysis/response to chat for user to see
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

        # Calculate daily PnL (from latest summary if available)
        summaries = self.models.get_summaries(agent_id, 1)
        prev_total = None
        if summaries:
            import json
            prev = json.loads(summaries[0]["content"])
            prev_total = prev.get("total_asset")

        daily_pnl = round(acct["total_asset"] - prev_total, 2) if prev_total else 0.0
        cumulative_pnl = round(acct["total_asset"] - 1000000.00, 2)

        # Get today's kline data for reference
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

        import json
        parsed["daily_pnl"] = daily_pnl
        parsed["cumulative_pnl"] = cumulative_pnl
        parsed["total_asset"] = acct["total_asset"]
        parsed["cash"] = acct["cash"]
        pos_value = sum(p["market_value"] for p in positions)
        parsed["position_value"] = pos_value

        self.models.save_summary(agent_id, summary_date, json.dumps(parsed, ensure_ascii=False))
        logger.info(f"Agent {agent_id} daily summary saved for {summary_date}")

    def _process_chat(self, agent_id: int, content: str):
        """Process a user chat message: agent just acknowledges, no trading."""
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
```

**5.2 验证**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -c "
from db import Database
from agent.models import AgentModels
from agent.manager import AgentManager
db = Database(':memory:')
db.init_tables()
m = AgentModels(db)
aid = m.add_agent('测试', '保守')
# Just test the model works, manager needs config
print('Manager module loaded OK')
"
```

**5.3 Commit**

```bash
git add agent/manager.py
git commit -m "feat: add AgentManager orchestrator for init/daily/min5/summary/chat"
```

---

## Task 6: 调度器整合 + config 改造

**修改文件:** `scheduler.py`, `config.yaml`, `run.py`

### 步骤

**6.1 修改 `config.yaml` — 追加 LLM 配置段**

```yaml
llm:
  provider: "openai"
  base_url: "https://api.deepseek.com/v1"
  api_key: ""
  model: "deepseek-chat"
  temperature: 0.3
```

**6.2 修改 `scheduler.py`**

在 `__init__` 末尾新增 `_agent_manager` 和 `_executor`：

```python
from concurrent.futures import ThreadPoolExecutor
from agent.models import AgentModels
from agent.manager import AgentManager

class Scheduler:
    def __init__(self, db, config: dict):
        # ... 原有代码 ...
        self._agent_manager = None
        self._executor = ThreadPoolExecutor(max_workers=2)
        # 如果有 LLM 配置且 api_key 非空，初始化 Agent 管理器
        if config.get('llm', {}).get('api_key'):
            self._agent_manager = AgentManager(
                AgentModels(db), config, db
            )
```

在 `sync_daily()` 末尾（`logger.info("Daily sync complete...")` 之前或之后）追加：

```python
        if self._agent_manager:
            logger.info("Triggering agent daily analysis")
            self._agent_manager.on_daily_sync()
```

在 `sync_min5()` 末尾（`logger.info("Min5 sync complete...")` 之后）追加：

```python
        if self._agent_manager:
            self._agent_manager.on_min5_sync()
```

新增方法：

```python
    def sync_daily_summary(self):
        if not self.is_trading_day():
            logger.info("Not a trading day, skipping daily summary")
            return
        if self._agent_manager:
            logger.info("Starting agent daily summary")
            self._agent_manager.on_daily_summary()
```

在 `start()` 中注册新任务：

```python
        # 在现有的 add_job 之后追加
        self._scheduler.add_job(
            self.sync_daily_summary,
            CronTrigger(hour=16, minute=1),
            id='daily_summary',
            name='Agent daily trade summary',
            misfire_grace_time=300,
        )
```

**6.3 验证**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -c "
from db import Database
from scheduler import Scheduler
import yaml
with open('config.yaml', 'r') as f:
    config = yaml.safe_load(f)
db = Database(':memory:')
db.init_tables()
s = Scheduler(db, config)
print('Scheduler with agent integration OK')
"
```

**6.4 Commit**

```bash
git add scheduler.py config.yaml
git commit -m "feat: integrate agent manager into scheduler, add LLM config"
```

---

## Task 7: Web UI — Agent 路由 + 模板

**修改文件:** `app.py`, `base.html`, `style.css`
**创建文件:** `templates/agents/`, `templates/settings.html`

### 步骤

**7.1 在 `app.py` 注册 Agent Blueprint**

在 `create_app()` 顶部 import：

```python
from agent.models import AgentModels
from agent.manager import AgentManager
```

在 `create_app()` 中 `app = Flask(__name__)` 之后注入 manager：

```python
    # Agent manager
    agent_models = AgentModels(db)
    agent_manager = None
    if config.get('llm', {}).get('api_key'):
        agent_manager = AgentManager(agent_models, config, db)
    app.config['agent_models'] = agent_models
    app.config['agent_manager'] = agent_manager
```

**7.2 Agent 列表页路由**

```python
    @app.route('/agents')
    def agent_list():
        models = current_app.config['agent_models']
        agents = models.list_agents()
        # 获取每个 Agent 今日交易数
        today = date.today().isoformat()
        trade_counts = {}
        for a in agents:
            trades = models.get_trades_today(a['id'])
            trade_counts[a['id']] = len(trades)
        return render_template('agents/list.html', agents=agents,
                               trade_counts=trade_counts)

    @app.route('/agents/create', methods=['POST'])
    def agent_create():
        models = current_app.config['agent_models']
        mgr = current_app.config['agent_manager']
        name = request.form.get('name', '').strip()
        style = request.form.get('style_hint', '').strip()
        if not name or not style:
            return '名称和提示词不能为空', 400
        agent_id = models.add_agent(name, style)
        if mgr:
            mgr.init_agent(agent_id)
        return '', 204, {'HX-Location': f'/agents/{agent_id}'}

    @app.route('/agents/<int:agent_id>/delete', methods=['POST'])
    def agent_delete(agent_id):
        models = current_app.config['agent_models']
        models.delete_agent(agent_id)
        return '', 204, {'HX-Location': '/agents'}

    @app.route('/agents/<int:agent_id>/toggle', methods=['POST'])
    def agent_toggle(agent_id):
        models = current_app.config['agent_models']
        agent = models.get_agent(agent_id)
        if agent:
            models.set_enabled(agent_id, not agent['enabled'])
        return '', 204
```

**7.3 Agent 详情页路由（4 个 Tab，通过 query param 切换）**

```python
    @app.route('/agents/<int:agent_id>')
    def agent_detail(agent_id):
        models = current_app.config['agent_models']
        agent = models.get_agent(agent_id)
        if not agent:
            return 'Agent not found', 404
        tab = request.args.get('tab', 'overview')
        acct = models.get_account(agent_id)
        positions = models.get_positions(agent_id)
        trades = models.get_trades(agent_id, 50)
        summaries = models.get_summaries(agent_id)
        chats = models.get_chats(agent_id, 50)
        return render_template('agents/detail.html',
                               agent=agent, acct=acct,
                               positions=positions, trades=trades,
                               summaries=summaries, chats=chats,
                               active_tab=tab)

    @app.route('/agents/<int:agent_id>/chat', methods=['POST'])
    def agent_chat(agent_id):
        models = current_app.config['agent_models']
        mgr = current_app.config['agent_manager']
        content = request.form.get('content', '').strip()
        if not content:
            return '消息不能为空', 400
        models.add_chat(agent_id, 'user', content)
        if mgr:
            mgr.chat_message(agent_id, content)
        return '', 204
```

**7.4 Agent 编辑页 + 系统设置页**

```python
    @app.route('/agents/<int:agent_id>/edit', methods=['GET', 'POST'])
    def agent_edit(agent_id):
        models = current_app.config['agent_models']
        if request.method == 'POST':
            style = request.form.get('style_hint', '').strip()
            if style:
                models.update_style_hint(agent_id, style)
            return '', 204, {'HX-Location': f'/agents/{agent_id}'}
        agent = models.get_agent(agent_id)
        return render_template('agents/edit.html', agent=agent)

    @app.route('/settings', methods=['GET', 'POST'])
    def settings():
        if request.method == 'POST':
            cfg = current_app.config['stock_config']
            cfg.setdefault('llm', {})
            cfg['llm']['base_url'] = request.form.get('base_url', 'https://api.deepseek.com/v1')
            cfg['llm']['api_key'] = request.form.get('api_key', '')
            cfg['llm']['model'] = request.form.get('model', 'deepseek-chat')
            try:
                cfg['llm']['temperature'] = float(request.form.get('temperature', 0.3))
            except ValueError:
                pass
            # 持久化到 config.yaml
            with open('config.yaml', 'w', encoding='utf-8') as f:
                import yaml
                yaml.dump(cfg, f, allow_unicode=True)
            return '', 204, {'HX-Location': '/settings'}
        cfg = current_app.config['stock_config']
        return render_template('settings.html', llm=cfg.get('llm', {}))
```

**7.5 在 `app.py` 顶部 import**

```python
from datetime import date
```

**7.6 修改 `base.html` 导航栏**

在导航栏末尾追加两个链接：

```html
<a href="/agents" class="nav-link">交易员</a>
<a href="/settings" class="nav-link">设置</a>
```

**7.7 创建模板文件**

**`templates/agents/list.html`** — Agent 列表：

```html
{% extends "base.html" %}
{% block content %}
<h2>交易员列表</h2>
<div class="actions">
  <button class="btn" onclick="showCreateForm()">创建交易员</button>
</div>

<div id="create-form" style="display:none;">
  <form hx-post="/agents/create" hx-target="body" hx-swap="beforeend">
    <label>名称：<input type="text" name="name" required></label><br>
    <label>风格提示词：<textarea name="style_hint" rows="6" cols="60" required></textarea></label><br>
    <button type="submit">创建</button>
    <button type="button" onclick="hideCreateForm()">取消</button>
  </form>
</div>

<table class="data-table">
  <tr><th>名称</th><th>状态</th><th>总资产</th><th>累计盈亏</th><th>今日操作</th><th>操作</th></tr>
  {% for a in agents %}
  <tr>
    <td><a href="/agents/{{ a.id }}">{{ a.name }}</a></td>
    <td>{{ '运行中' if a.enabled else '已停止' }}</td>
    <td>{{ '%.2f'|format(a.total_asset) if a.total_asset else '—' }}</td>
    <td class="{{ 'up' if a.total_asset and a.total_asset > 1000000 else 'down' }}">
      {{ ('%+.2f'|format(a.total_asset - 1000000)) if a.total_asset else '—' }}
    </td>
    <td>{{ trade_counts.get(a.id, 0) }}</td>
    <td>
      <button hx-post="/agents/{{ a.id }}/toggle" hx-swap="none">{{ '暂停' if a.enabled else '启动' }}</button>
      <a href="/agents/{{ a.id }}/edit">编辑</a>
      <button hx-post="/agents/{{ a.id }}/delete" hx-confirm="确认删除？" hx-swap="none">删除</button>
    </td>
  </tr>
  {% endfor %}
</table>

<script>
function showCreateForm() { document.getElementById('create-form').style.display = 'block'; }
function hideCreateForm() { document.getElementById('create-form').style.display = 'none'; }
</script>
{% endblock %}
```

**`templates/agents/detail.html`** — Agent 详情（4 Tab）：

```html
{% extends "base.html" %}
{% block content %}
<h2>{{ agent.name }}</h2>

<div class="tabs">
  <a href="?tab=overview" class="tab {{ 'active' if active_tab=='overview' }}">账户概览</a>
  <a href="?tab=trades" class="tab {{ 'active' if active_tab=='trades' }}">交易记录</a>
  <a href="?tab=summary" class="tab {{ 'active' if active_tab=='summary' }}">复盘报告</a>
  <a href="?tab=chat" class="tab {{ 'active' if active_tab=='chat' }}">对话</a>
</div>

{% if active_tab == 'overview' %}
<div class="account-cards">
  <div class="card">总资产<br><strong>{{ '%.2f'|format(acct.total_asset) if acct else '—' }}</strong></div>
  <div class="card">可用现金<br><strong>{{ '%.2f'|format(acct.cash) if acct else '—' }}</strong></div>
  <div class="card">持仓市值<br><strong>{{ '%.2f'|format(positions|sum(attribute='market_value')) }}</strong></div>
  <div class="card">累计盈亏<br><strong class="{{ 'up' if acct and acct.total_asset >= 1000000 else 'down' }}">
    {{ ('%+.2f'|format(acct.total_asset - 1000000)) if acct else '—' }}</strong></div>
</div>
<h3>持仓明细</h3>
<table class="data-table">
  <tr><th>代码</th><th>名称</th><th>股数</th><th>成本</th><th>现价</th><th>市值</th><th>盈亏</th></tr>
  {% for p in positions %}
  <tr>
    <td>{{ p.code }}</td><td>{{ p.name }}</td><td>{{ p.quantity }}</td>
    <td>{{ '%.4f'|format(p.avg_cost) }}</td><td>{{ '%.2f'|format(p.current_price) }}</td>
    <td>{{ '%.2f'|format(p.market_value) }}</td>
    <td class="{{ 'up' if p.current_price >= p.avg_cost else 'down' }}">
      {{ '%+.2f%%'|format((p.current_price - p.avg_cost) / p.avg_cost * 100) }}
    </td>
  </tr>
  {% else %}
  <tr><td colspan="7">无持仓</td></tr>
  {% endfor %}
</table>
{% elif active_tab == 'trades' %}
<table class="data-table">
  <tr><th>时间</th><th>代码</th><th>名称</th><th>方向</th><th>价格</th><th>数量</th><th>金额</th><th>理由</th></tr>
  {% for t in trades %}
  <tr>
    <td>{{ t.trade_time[:16] }}</td><td>{{ t.code }}</td><td>{{ t.name }}</td>
    <td class="{{ 'up' if t.direction=='buy' else 'down' }}">{{ '买入' if t.direction=='buy' else '卖出' }}</td>
    <td>{{ '%.2f'|format(t.price) }}</td><td>{{ t.quantity }}</td>
    <td>{{ '%.2f'|format(t.amount) }}</td><td>{{ t.reason[:30] }}{{ '…' if t.reason|length > 30 }}</td>
  </tr>
  {% else %}
  <tr><td colspan="8">暂无交易记录</td></tr>
  {% endfor %}
</table>
{% elif active_tab == 'summary' %}
{% for s in summaries %}
<div class="summary-item">
  <h4>{{ s.summary_date }} <button onclick="toggleSummary(this)">展开</button></h4>
  <pre style="display:none;">{{ s.content }}</pre>
</div>
{% else %}
<p>暂无复盘记录</p>
{% endfor %}
{% elif active_tab == 'chat' %}
<div id="chat-box" style="max-height:400px;overflow-y:auto;border:1px solid #ccc;padding:8px;">
  {% for c in chats|reverse %}
  <div class="chat-msg {{ c.role }}">
    <strong>{{ '你' if c.role=='user' else agent.name }}:</strong> {{ c.content }}
    <small class="chat-time">{{ c.created_at[:16] }}</small>
  </div>
  {% endfor %}
</div>
<form hx-post="/agents/{{ agent.id }}/chat" hx-target="#chat-box" hx-swap="beforeend"
      hx-on::after-request="this.reset()">
  <input type="text" name="content" placeholder="输入指令..." required style="width:80%">
  <button type="submit">发送</button>
</form>
{% endif %}
{% endblock %}
```

**`templates/agents/edit.html`** — 编辑页：

```html
{% extends "base.html" %}
{% block content %}
<h2>编辑 {{ agent.name }}</h2>
<form method="POST">
  <label>交易风格提示词：<br>
    <textarea name="style_hint" rows="10" cols="60">{{ agent.style_hint }}</textarea>
  </label><br>
  <button type="submit">保存</button>
  <a href="/agents/{{ agent.id }}">取消</a>
</form>
{% endblock %}
```

**`templates/settings.html`** — 设置页：

```html
{% extends "base.html" %}
{% block content %}
<h2>系统设置</h2>
<form method="POST">
  <label>API Base URL：<br><input type="text" name="base_url" value="{{ llm.base_url or 'https://api.deepseek.com/v1' }}" size="50"></label><br>
  <label>API Key：<br><input type="password" name="api_key" value="{{ llm.api_key or '' }}" size="50"></label><br>
  <label>Model：<br><input type="text" name="model" value="{{ llm.model or 'deepseek-chat' }}"></label><br>
  <label>Temperature：<br><input type="range" name="temperature" min="0" max="1" step="0.1"
         value="{{ llm.temperature or 0.3 }}"> <span id="temp-val">{{ llm.temperature or 0.3 }}</span></label><br>
  <button type="submit">保存</button>
</form>
<script>
document.querySelector('[name=temperature]').addEventListener('input', function() {
  document.getElementById('temp-val').textContent = this.value;
});
</script>
{% endblock %}
```

**7.8 补充 `style.css`**

追加样式：

```css
/* Agent UI */
.account-cards { display: flex; gap: 12px; margin: 16px 0; }
.card { flex: 1; padding: 16px; background: #f5f5f5; border-radius: 8px; text-align: center; font-size: 14px; }
.card strong { display: block; font-size: 20px; margin-top: 4px; }
.up { color: #e74c3c; }  /* A股红色涨 */
.down { color: #27ae60; }  /* 绿色跌 */
.tabs { display: flex; gap: 0; margin: 16px 0; border-bottom: 2px solid #ddd; }
.tab { padding: 8px 16px; text-decoration: none; color: #555; border-bottom: 2px solid transparent; margin-bottom: -2px; }
.tab.active { color: #000; border-bottom-color: #3498db; }
.chat-msg { margin: 8px 0; padding: 8px; border-radius: 6px; }
.chat-msg.user { background: #e3f2fd; }
.chat-msg.agent { background: #f3e5f5; }
.chat-time { color: #999; font-size: 11px; margin-left: 8px; }
.summary-item { margin: 12px 0; padding: 8px; border: 1px solid #ddd; border-radius: 6px; }
.summary-item pre { white-space: pre-wrap; font-size: 13px; max-height: 300px; overflow-y: auto; }
```

**7.9 Commit**

```bash
git add app.py templates/agents/ templates/settings.html templates/base.html static/style.css
git commit -m "feat: add agent management routes, templates, and settings page"
```

---

## Task 8: 测试

**创建/修改文件:** `tests/test_agent_models.py`, `tests/test_agent_account.py`, `tests/test_agent_engine.py`

### 步骤

**8.1 `tests/test_agent_models.py`** — 覆盖 AgentModels CRUD

```python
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
```

运行测试：

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -m pytest tests/test_agent_models.py -v
```

**8.2 `tests/test_agent_account.py`**

```python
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
        assert pos["avg_cost"] == 1500.0  # cost unchanged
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
        expected = (1000000.0 - 10000.0) + (100 * 100.0)  # cash + market_value
        assert abs(acct["total_asset"] - expected) < 0.01
```

运行测试：

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -m pytest tests/test_agent_account.py -v
```

**8.3 `tests/test_agent_engine.py`**

```python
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
```

运行测试：

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -m pytest tests/test_agent_engine.py -v
```

**8.4 全量测试**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -m pytest tests/ -v
```

确认原有测试仍全部通过，新测试通过。

**8.5 Commit**

```bash
git add tests/test_agent_models.py tests/test_agent_account.py tests/test_agent_engine.py
git commit -m "test: add unit tests for agent models, account, and engine"
```

---

## Task 9: 集成验证

### 步骤

**9.1 确保 `requirements.txt` 已追加 `openai>=1.0`**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && grep -q openai requirements.txt || echo "openai>=1.0" >> requirements.txt
```

**9.2 确保 `agent/__init__.py` 存在且为空**

```bash
touch agent/__init__.py
```

**9.3 运行完整测试套件**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && python3 -m pytest tests/ -v
```

**9.4 快速启动验证（无 API Key 时跳过 Agent 初始化）**

```bash
cd /sessions/tender-kind-ramanujan/mnt/本地数据维护/ && timeout 5 python3 -c "
import yaml
from db import Database
from scheduler import Scheduler
with open('config.yaml') as f:
    config = yaml.safe_load(f)
db = Database(':memory:')
db.init_tables()
s = Scheduler(db, config)
s.start()
print('System started OK (agent manager not initialized when api_key is empty)')
"
```

**9.5 最终 Commit**

```bash
git add -A
git commit -m "feat: complete trading agent system with LLM-driven decision making"
```

---

## 执行顺序总结

| # | 任务 | 提交信息 | 可独立测试 |
|---|------|---------|:---:|
| 1 | db.py 追加 6 张表 | `feat: add 6 agent tables` | ✅ |
| 2 | agent/models.py | `feat: add AgentModels` | ✅ |
| 3 | agent/engine.py | `feat: add LLM engine` | ✅ |
| 4 | agent/account.py | `feat: add account operations` | ✅ |
| 5 | agent/manager.py | `feat: add AgentManager` | (需 model+engine) |
| 6 | scheduler + config | `feat: integrate agent into scheduler` | ✅ |
| 7 | Web UI 路由 + 模板 | `feat: add agent UI pages` | (需前序) |
| 8 | 测试 | `test: add agent unit tests` | ✅ |
| 9 | 集成验证 | `feat: complete trading agent` | — |
