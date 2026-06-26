# LLM 驱动交易员 Agent 设计文档

## 概述

在现有本地股票数据维护系统基础上，引入多个 LLM 驱动（DeepSeek API）的交易员 Agent。每个 Agent 拥有独立的交易风格提示词、100 万元模拟账户，基于实时行情数据自主决策交易，支持用户通过对话干预纠正行为，每日自动生成详细复盘总结。

---

## 架构

```
┌─────────────────────────────────────────────────────────────┐
│                     Web UI (Flask)                          │
│   Agent管理 │ 详情/持仓/交易/复盘/聊天 │ 系统设置           │
├─────────────────────────────────────────────────────────────┤
│                  路由层 (app.py)                             │
├─────────────────────────────────────────────────────────────┤
│        ┌──────────────────────────────────────┐             │
│        │          agent/ 包                    │             │
│        │  ┌──────────┐ ┌──────────┐           │             │
│        │  │ models.py│ │ engine.py│           │             │
│        │  │ 数据库操作 │ │LLM调用+解析│         │             │
│        │  └──────────┘ └──────────┘           │             │
│        │  ┌──────────┐ ┌──────────┐           │             │
│        │  │account.py│ │manager.py│           │             │
│        │  │ 账户运算   │ │ 编排入口  │           │             │
│        │  └──────────┘ └──────────┘           │             │
│        └──────────────────────────────────────┘             │
├─────────────────────────────────────────────────────────────┤
│  scheduler.py [改造]   │   db.py   │  tdx.py                │
│  sync 后异步触发 Agent  │   + 6 张表  │   (不变)              │
├─────────────────────────────────────────────────────────────┤
│  config.yaml [追加]    │   stockdata.db                      │
│  llm: 配置             │   新增 6 张表                        │
└─────────────────────────────────────────────────────────────┘
```

### 新增模块

| 模块 | 文件 | 职责 |
|------|------|------|
| Agent 数据库操作 | `agent/models.py` | 6 张 Agent 相关表的增删改查 |
| LLM 引擎 | `agent/engine.py` | 组装 Prompt、调 DeepSeek API、解析 JSON 响应 |
| 账户运算 | `agent/account.py` | 买入/卖出校验、持仓更新、盈亏计算 |
| 主编排器 | `agent/manager.py` | 初始化、推送、复盘、聊天的编排入口 |
| 调度器改造 | `scheduler.py` | sync_daily/min5 追加 Agent 触发 + 16:01 复盘任务 |
| Web 路由 | `app.py` | 新增 4 个 Agent 相关页面 + 1 个设置页面 |

---

## 数据库设计（新增 6 张表）

### agent_configs — Agent 配置

```sql
CREATE TABLE agent_configs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    style_hint  TEXT NOT NULL,               -- 交易风格提示词
    enabled     INTEGER NOT NULL DEFAULT 1,  -- 1=运行中, 0=停止
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
```

### agent_accounts — 模拟账户

```sql
CREATE TABLE agent_accounts (
    agent_id    INTEGER PRIMARY KEY,
    total_asset REAL NOT NULL DEFAULT 1000000.00,
    cash        REAL NOT NULL DEFAULT 1000000.00,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
);
```

### agent_positions — 持仓明细

```sql
CREATE TABLE agent_positions (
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
```

### trade_records — 交易记录

```sql
CREATE TABLE trade_records (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id    INTEGER NOT NULL,
    code        TEXT NOT NULL,
    name        TEXT NOT NULL,
    direction   TEXT NOT NULL,               -- 'buy' 或 'sell'
    price       REAL NOT NULL,
    quantity    INTEGER NOT NULL,
    amount      REAL NOT NULL,
    trade_time  TEXT NOT NULL,
    reason      TEXT NOT NULL,
    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
);
```

### daily_summaries — 每日复盘

```sql
CREATE TABLE daily_summaries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id     INTEGER NOT NULL,
    summary_date TEXT NOT NULL,
    content      TEXT NOT NULL,               -- JSON
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(agent_id, summary_date),
    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
);
```

### agent_chat — 对话记录

```sql
CREATE TABLE agent_chat (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id    INTEGER NOT NULL,
    role        TEXT NOT NULL,                -- 'user' 或 'agent'
    content     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (agent_id) REFERENCES agent_configs(id)
);
```

---

## Agent 引擎 — 三级推送策略

### 推送内容分级

| 触发时机 | 数据量 | 是否带账户状态 |
|----------|--------|:---:|
| ① 初始化 Agent | 200 根日线 + 全部 5 分钟线 | 带（空仓） |
| ② 每日 16:00 日线同步后 | 最近 20 根日线 + 上一个交易日全部 5 分钟线 | 带 |
| ③ 盘中 5 分钟线更新时 | 仅最新一根 5 分钟 K 线 | **不带** |

### Prompt 注入 — 用户指示

用户通过聊天框发出的消息，在每次推送时取**最近 5 条**注入 Prompt 头部：

```
★ 用户对你的指示（最近的 5 条）：
  [2026-06-26 14:30] 用户说：下一次如果茅台跌破1500就加仓
  [2026-06-26 11:20] 用户说：宁德时代仓位太重了，找机会减一半

请优先遵循用户指示，然后再根据你的交易风格做出判断。
```

### LLM 调用配置

```yaml
llm:
  provider: "openai"
  base_url: "https://api.deepseek.com/v1"
  api_key: "sk-xxx"
  model: "deepseek-chat"
  temperature: 0.3
```

### 错误处理

| 场景 | 处理 |
|------|------|
| API 超时 | 重试 2 次，间隔 5s，失败则跳过 |
| JSON 解析失败 | 日志警告、保留原始响应、本次不交易 |
| 交易校验不通过 | 单笔跳过并记录，不影响其他交易 |
| 空回复或不安全回复 | 视为 hold |

---

## 调度器改造

### 改动点

| 任务 | 改动 | 触发时机 |
|------|------|----------|
| `sync_daily()` | 末尾追加 `manager.on_daily_sync()` | 16:00 同步完成后 |
| `sync_min5()` | 末尾追加 `manager.on_min5_sync()` | 每 5 分钟同步完成后 |
| `sync_daily_summary()` | **新增** | 16:01 |

所有 Agent 调用通过 `ThreadPoolExecutor(max_workers=2)` 异步执行，不阻塞主进程。

---

## 完整数据流

### 1. 创建 Agent

```
用户 Web 表单 → models.add_agent() → agent_configs + agent_accounts(100万)
  → manager.init_agent(id)
    → db 获取标的池全部代码
    → db 获取最近 200 根日线 + 全部 5 分钟线
    → engine.call_llm(风格提示词 + 数据)
    → 有建仓 → account.buy() → trade_records → 更新账户
```

### 2. 每日 16:00 日线同步后

```
scheduler.sync_daily() → 同步结束
  → manager.on_daily_sync()  # 线程池
    → 遍历所有 enabled Agent
      → 获取最近 5 条用户指示
      → 获取最近 20 根日线 + 上一个交易日 5 分线
      → 组装完整 Prompt → engine.call_llm()
      → 有交易 → account.buy/sell → trade_records
      → Agent 回复写入 agent_chat
```

### 3. 盘中 5 分钟线更新后

```
scheduler.sync_min5() → 同步结束
  → manager.on_min5_sync()  # 线程池
    → 遍历所有 enabled Agent
      → 获取最近 5 条用户指示
      → 获取最新一根 5 分钟 K 线
      → 组装极简 Prompt（无账户状态）
      → engine.call_llm()
      → 有交易 → account.buy/sell → 校验后写入
      → 无交易 → 仅 DEBUG 日志
```

### 4. 每日 16:01 复盘

```
scheduler.sync_daily_summary()
  → manager.on_daily_summary()  # 线程池
    → 遍历所有 enabled Agent
      → 获取今日交易记录
      → 获取当前账户 + 持仓 + 盈亏
      → 组装复盘 Prompt（不含用户指示）
      → engine.call_llm() → models.save_summary()
```

### 5. 用户聊天

```
用户发送消息 → models.add_chat(role='user', content=...)
  → manager.chat_message(agent_id, content)
    → engine.call_llm(仅风格 + "用户对你说：{content}")
    → 不传 K 线数据，仅意图理解
    → models.add_chat(role='agent', content=回复)
    → 不交易、不触发账户操作
```

### 账户运算说明

`account.py` 中 `total_asset` 的计算方式：

```
total_asset = cash + SUM(agent_positions.market_value)
```

在每次交易后由 `account.py` 在应用层重新计算并更新到 `agent_accounts` 表（SQLite 不支持子查询作为计算列）。

买卖校验规则：

| 操作 | 校验 | 不通过处理 |
|------|------|-----------|
| 买入 | `quantity × price ≤ cash` | 跳过该笔，日志记录 |
| 卖出 | `quantity ≤ 当前持仓 quantity` | 跳过该笔，日志记录 |
| 卖出 | `code ∈ 当前持仓` | 跳过该笔，日志记录 |

校验失败不影响同一次推送中其他代码的交易操作。

---

## Web UI 页面

### 导航栏新增

```
仪表盘 | 指数 | 板块 | 股票 | 数据查看 | 交易员 | 设置(⚙)
```

### Agent 列表页 (`/agents`)

- 表格：名称、状态（运行/停止）、总资产、累计盈亏、今日操作数
- 创建按钮 → 弹出表单（名称 + 风格提示词 textarea）
- 删除按钮（确认后级联删除全部关联数据）
- 启停开关

### Agent 详情页 (`/agents/<id>`) — 4 个 Tab

| Tab | 内容 |
|-----|------|
| 账户概览 | 总资产/现金/持仓市值/今日盈亏/累计盈亏 + 持仓列表 |
| 交易记录 | 历史交易记录翻页表 |
| 复盘报告 | 每日复盘列表，点击展开渲染 |
| 对话 | 聊天框（消息列表 + 输入框 + 发送按钮） |

### Agent 编辑页 (`/agents/<id>/edit`)

- style_hint 回填 textarea，可修改保存

### 系统设置页 (`/settings`)

- API Base URL（默认 `https://api.deepseek.com/v1`）
- API Key（密码框）
- Model 名称（默认 `deepseek-chat`）
- Temperature（滑块 0-1，默认 0.3）

---

## 方案决策

| 选项 | 选择 | 理由 |
|------|------|------|
| Agent 数量 | 多个 | 可同时运行不同风格策略做对比 |
| 决策引擎 | LLM 驱动 (DeepSeek) | 灵活，风格可完全由提示词定义 |
| 风控 | LLM 全权 + 交易时二次校验 | 信任风格提示词，但防止简单错误 |
| 推送策略 | 三级分级（初始化/日线/5分） | 大幅节省 token 开销 |
| 用户交互 | 聊天框 → Prompt 注入 | 可干预但不打断自动化流程 |
| 复盘存储 | JSON 整体存入 | 灵活扩展，无需频繁改表结构 |
