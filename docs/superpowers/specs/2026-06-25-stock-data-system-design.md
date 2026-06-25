# 中低频股票量化系统 — 本地数据维护 设计文档

## 概述

构建一个本地股票数据维护系统，面向个人用户，通过 Web UI 管理关注的指数、板块和股票代码，基于通达信数据接口自动维护日线和 5 分钟 K 线数据库。

---

## 架构

```
┌──────────────────────────────────────────────────┐
│                   Web UI (Flask)                  │
│         表单管理 │ 数据查看 │ 系统状态             │
├──────────────────────────────────────────────────┤
│  路由层 (app.py)                                  │
│  模板层 (Jinja2 + htmx + ECharts)                 │
├──────────────────────────────────────────────────┤
│              服务层                               │
│  ┌──────────┐ ┌──────────┐ ┌──────────────┐      │
│  │ tdx.py   │ │ db.py    │ │ scheduler.py │      │
│  │ 数据接口  │ │ 数据库    │ │ 定时任务      │      │
│  └──────────┘ └──────────┘ └──────────────┘      │
├──────────────────────────────────────────────────┤
│  SQLite (stockdata.db)    │  config.yaml         │
└──────────────────────────────────────────────────┘
```

### 模块职责

| 模块 | 文件 | 职责 |
|------|------|------|
| 应用入口 | `run.py` | 启动 Flask，注册调度器 |
| Web 路由 | `app.py` | 所有页面路由和 API 端点 |
| 数据库 | `db.py` | 建表、增删改查、K 线写入/查询 |
| 数据接口 | `tdx.py` | 封装 pytdx，提供日线和 5 分钟线获取 |
| 调度器 | `scheduler.py` | APScheduler 定时任务，交易日过滤 |
| 配置 | `config.yaml` | 通达信路径、数据库路径、时间参数等 |

### 数据流

```
用户添加代码 → 写入代码管理表
     ↓ (用户手动点击"初始化")
tdx.py 拉取最近 200 根 K 线 → db.py 写入 K 线表

每日 16:00 → scheduler.py → 交易日判断 → tdx.py 拉取日线增量 → db.py 写入
每 5 分钟   → scheduler.py → 交易日判断 → tdx.py 拉取 5 分钟线 → db.py 写入
```

---

## 技术栈

| 层级 | 选型 | 说明 |
|------|------|------|
| Web 框架 | Flask | 轻量，匹配单用户场景 |
| 模板 | Jinja2 | Flask 内置 |
| 前端交互 | htmx | 局部刷新、异步提交，无需写 JS |
| 图表 | ECharts (CDN) | K 线图、成交量图 |
| 数据库 | SQLite | 单文件，零配置 |
| 数据接口 | pytdx | 通达信数据接口 Python 封装 |
| 定时任务 | APScheduler | BackgroundScheduler 后台线程 |
| 交易日历 | exchange_calendars | 自动获取上交所交易日历 |
| 配置 | config.yaml | YAML 格式 |

---

## 数据库设计

### 代码管理表（3 张）

```sql
CREATE TABLE important_indexes (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE important_sectors (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE important_stocks (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
```

### K 线数据表（2 张）

```sql
CREATE TABLE daily_kline (
    trade_date TEXT NOT NULL,     -- 'YYYY-MM-DD'
    code       TEXT NOT NULL,
    name       TEXT NOT NULL,
    open       REAL,
    high       REAL,
    low        REAL,
    close      REAL,
    volume     REAL,
    PRIMARY KEY (trade_date, code)
);

CREATE TABLE min5_kline (
    trade_time TEXT NOT NULL,     -- 'YYYY-MM-DD HH:MM:SS'
    code       TEXT NOT NULL,
    name       TEXT NOT NULL,
    open       REAL,
    high       REAL,
    low        REAL,
    close      REAL,
    volume     REAL,
    PRIMARY KEY (trade_time, code)
);
```

### 设计要点

- `(日期/时间, code)` 联合主键，插入时 `INSERT OR REPLACE` 实现增量覆盖
- 名称冗余存储，代码管理表中改名时通过 `db.py` 统一入口级联更新 K 线表
- `volume` 使用 REAL 兼容非整数成交量

---

## 数据接口层 (`tdx.py`)

### 对外函数

| 函数 | 用途 | 调用时机 |
|------|------|----------|
| `fetch_daily_kline(code, count=200)` | 获取日线 K 线 | 初始化、每日 16:00 增量 |
| `fetch_min5_kline(code, count=200)` | 获取 5 分钟 K 线 | 初始化、每 5 分钟增量 |
| `check_tdx_available()` | 检测通达信连通性 | 系统状态展示 |

### 实现策略

- 日线数据优先走本地文件解析（`TDXLocalReader`），读取 `.day` 文件
- 5 分钟线走 TCP 接口（`TdxHq_API`），连接通达信 7709 端口
- 日线增量：获取最近 N 根 K 线 → 对比已有日期 → 只写新日期
- 5 分钟线增量：获取当日数据 → `INSERT OR REPLACE` 按唯一键写入
- 超时 + 重试（3 次递增间隔），失败向上抛异常

### 异常定义

- `TDXConnectionError` — 连接失败
- `TDXDataError` — 数据解析异常

---

## 调度器 (`scheduler.py`)

### 定时任务

| 任务 | 触发时间 | 执行逻辑 |
|------|----------|----------|
| 日线同步 | 每日 16:00 | 遍历所有代码 → 拉取最近 1-2 根日线 → 增量写入 |
| 5 分钟线同步 | 交易日 9:25~15:05，每 5 分钟 | 遍历所有代码 → 拉取当日 5 分钟线 → 增量写入 |

### 交易日判断

- 使用 `exchange_calendars` 获取 `XSHG` 交易日历
- 非交易日直接跳过
- 5 分钟线任务额外判断当前时间是否在窗口内

### 容错

- 单个代码失败不影响其他代码（逐个 try/except）
- 重试 3 次，间隔递增（3s / 10s / 30s）
- 全部失败写入日志
- 失败计数可在 Web UI 查看

### 启动方式

- `run.py` 启动 Flask 后注册 `BackgroundScheduler`，后台线程运行

---

## Web UI 设计

### 页面结构（5 页）

1. **仪表盘** — 通达信连接状态、数据库大小、各表单代码数量、最近同步时间、失败计数
2. **重要指数管理** — 表格（代码/名称）、添加、删除、改名、初始化数据按钮
3. **重要板块管理** — 同指数页
4. **重要股票管理** — 同指数页
5. **数据查看** — 代码选择器 + K 线图（ECharts 蜡烛图 + 成交量） + 数据表格（翻页）

### 交互方式

- htmx 处理表单提交和局部刷新
- 添加/删除/改名即时生效
- 初始化按钮显示加载状态，完成后局部刷新

### 导航

- 顶部固定导航栏，5 个链接

---

## 初始化流程

- 用户在代码管理页添加代码后，数据初始为空
- 每个代码行有"初始化数据"按钮，用户手动点击触发
- 系统调用 `tdx.py` 拉取最近 200 根 K 线（日线 + 5 分钟线），写入数据库
- 已有数据的代码显示"重新初始化"按钮

---

## 项目文件结构

```
stockdata/
├── run.py              # 应用入口
├── app.py              # Flask 路由
├── db.py               # 数据库操作
├── tdx.py              # 通达信数据接口
├── scheduler.py        # 定时任务
├── config.yaml         # 配置文件
├── stockdata.db        # SQLite 数据库（自动生成）
├── templates/
│   ├── base.html       # 基础模板（导航栏）
│   ├── dashboard.html  # 仪表盘
│   ├── index_list.html # 指数/板块/股票管理（复用）
│   └── data_view.html  # 数据查看
└── static/
    └── style.css       # 样式
```
