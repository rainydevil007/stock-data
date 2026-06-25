# 腾讯财经 API 接口文档

## 1. fqkline API（日线/周线/月线 + 复权）

**地址：** `http://web.ifzq.gtimg.cn/appstock/app/fqkline/get`

### 参数

```
?param={tcode},{period},,{start_date},{end_date},{fq_type}
?param={tcode},{period},,,{count},{fq_type}
```

| 参数 | 可选值 | 说明 |
|------|--------|------|
| tcode | `sh000001`, `sz300573`, ... | 交易所前缀 + 代码 |
| period | `day`, `week`, `month` | K线周期 |
| start_date | `YYYY-MM-DD` | 开始日期（可选，留空配合 count） |
| end_date | `YYYY-MM-DD` | 结束日期（可选，留空配合 count） |
| count | 数字 | 拉取最近N条（与日期范围二选一） |
| fq_type | `qfq`, `hfq`, `bfq` | 前复权 / 后复权 / 不复权 |

### 示例

```
# 前复权日线，最近200条
http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sz300573,day,,,200,qfq

# 后复权日线，指定日期范围
http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600036,day,,2026-01-01,2026-06-25,hfq

# 月线，不复权
http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,month,,,60,bfq

# 周线，前复权
http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sz300573,week,,,100,qfq
```

### 返回格式

```json
{
  "code": 0,
  "msg": "",
  "data": {
    "sz300573": {
      "qfqday": [
        ["2026-06-25", "38.76", "40.30", "41.20", "37.82", "149939.000"],
        ["2026-06-24", "38.00", "39.47", "39.85", "37.62", "140215.000"]
      ],
      "qt": { ... },
      "mx_price": { ... },
      "prec": "36.440",
      "version": "18"
    }
  }
}
```

### K线数据字段

按 period 和 fq_type 不同，返回的 key 名不同：

| period + fq_type | key 名 |
|------------------|--------|
| `day + qfq` | `qfqday` |
| `day + hfq` | `hfqday` |
| `day + bfq` | `day` |
| `week + qfq` | `qfqweek` |
| `month + qfq` | `qfqmonth` |
| `week / month + bfq` | `week` / `month` |

（后复权同理，只需替换前缀。）

每条记录格式：

```
[date, open, close, high, low, volume]
```

- 注意：这里的 OHLC 顺序与通达信不同，通达信是 `[date, open, high, low, close, volume]`
- 指数（如 sh000001）无 qfqday，始终用 `day` key
- volume 单位：股（手 × 100）

### 其他返回字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `qt` | 对象 | 实时行情，见下方 qt 字段表 |
| `mx_price` | 对象 | 分时图数据（`mx` 分钟线 + `price` 分时点） |
| `prec` | string | 前收盘价 |
| `version` | string | 数据版本号 |

---

## 2. mkline API（分钟K线）

**地址：** `http://ifzq.gtimg.cn/appstock/app/kline/mkline`

### 参数

```
?param={tcode},{period},,{count}
```

| 参数 | 可选值 | 说明 |
|------|--------|------|
| tcode | `sh000001`, `sz300573`, ... | 交易所前缀 + 代码 |
| period | `m1`, `m5`, `m15`, `m30`, `m60` | 分钟K线周期 |
| count | 数字 | 拉取最近N条 |

**注意：** 该接口不支持 `day`, `week`, `month` 周期，日线请用 fqkline API。

### 示例

```
# 最近200条5分钟K线
http://ifzq.gtimg.cn/appstock/app/kline/mkline?param=sh000001,m5,,200

# 最近50条1分钟K线
http://ifzq.gtimg.cn/appstock/app/kline/mkline?param=sz300573,m1,,50

# 最近100条60分钟K线
http://ifzq.gtimg.cn/appstock/app/kline/mkline?param=sh600036,m60,,100
```

### 返回格式

```json
{
  "code": 0,
  "msg": "",
  "data": {
    "sh000001": {
      "m5": [
        ["202606251500", "4121.14", "4120.28", "4123.28", "4120.28", "14787498.000", {}, "0.25"],
        ["202606251455", "4119.66", "4121.11", "4121.83", "4119.30", "15213100.000", {}, "0.36"]
      ],
      "prec": "4110.81"
    }
  }
}
```

### K线数据字段

```
[datetime, open, close, high, low, volume, {}, pct_change]
```

| 索引 | 字段 | 格式 |
|------|------|------|
| 0 | datetime | `YYYYMMDDHHmm` |
| 1 | open | string |
| 2 | close | string |
| 3 | high | string |
| 4 | low | string |
| 5 | volume | string（股） |
| 6 | - | 空对象 `{}` |
| 7 | pct_change | string |

- 注意：这里的 OHLC 顺序与通达信不同，通达信是 `[open, high, low, close]`
- mkline 无复权概念，分钟线均为原始价格

---

## 3. qt 实时行情字段表

qt 数据嵌入在 fqkline 和 mkline 的返回中：`data.{tcode}.qt.{tcode}` 是一个数组，字段索引如下：

| 索引 | 字段名 | 说明 | 示例 |
|------|--------|------|------|
| 0 | market | 市场标记 | `"51"` |
| 1 | name | 名称 | `"兴齐眼药"` |
| 2 | code | 代码 | `"300573"` |
| 3 | price | 当前价 | `"40.30"` |
| 4 | yest_close | 昨收 | `"39.47"` |
| 5 | open | 开盘价 | `"38.76"` |
| 6 | volume | 成交量（手） | `"149341"` |
| 7 | buy_vol | 内盘（手） | `"72096"` |
| 8 | sell_vol | 外盘（手） | `"80919"` |
| 9 | bid1 | 买一价 | `"40.40"` |
| 10 | bid1_vol | 买一量 | `"138"` |
| 11-12 | bid2 / vol | 买二 | |
| 13-14 | bid3 / vol | 买三 | |
| 15-16 | bid4 / vol | 买四 | |
| 17-18 | bid5 / vol | 买五 | |
| 19 | ask1 | 卖一价 | `"40.41"` |
| 20 | ask1_vol | 卖一量 | `"2"` |
| 21-28 | ask2-5 / vol | 卖二 ~ 卖五 | |
| 29 | time_str | 时间字符串 | `""` |
| 30 | trade_time | 交易时间 | `"20260625154239"` |
| 31 | change | 涨跌额 | `"0.93"` |
| 32 | pct_chg | 涨跌幅 % | `"2.36"` |
| 33 | high | 最高价 | `"41.20"` |
| 34 | low | 最低价 | `"37.82"` |
| 35 | price_vol | 现价/成交量/成交额拼接 | `"40.40/153015/..."` |
| 36 | volume_hand | 成交量（手） | `"153015"` |
| 37 | amount | 成交额（万元） | `"60322"` |
| 38 | pe | 市盈率 | `"5.58"` |
| 39 | high_limit | 涨停价 | - |
| 40 | low_limit | 跌停价 | - |
| 41-44 | - | 保留 | |
| 45 | amplitude | 振幅 % | `"8.56"` |
| 46 | mkt_cap | 总市值（亿） | `"110.86"` |
| 47 | circulating_cap | 流通市值（亿） | `"144.36"` |
| 48 | pb | 市净率 | - |
| 49 | high52w | 52周最高 | - |
| 50 | low52w | 52周最低 | - |
| 51-86 | - | 更多字段 | |

**指数（sh000001 等）qt 字段映射不同**，字段3-6索引略有偏移，因为指数的字段排列与个股不完全一致。

---

## 4. 反爬注意事项

- 必须带 User-Agent 请求头
- 两次请求间隔建议 **300-800ms** 随机延迟
- 高频请求可能触发暂时封禁
- HTTP 可用，无需 HTTPS

---

## 5. 代码前缀规则

| 开头数字 | 交易所 | 前缀 |
|----------|--------|------|
| 6, 68, 9 | 上海 | `sh` |
| 0, 3, 8 | 深圳 | `sz` |
| 8 (88开头) | 北京/板块 | `bj` |

指数代码：
- `sh000001` — 上证指数
- `sh000300` — 沪深300
- `sz399001` — 深证成指
- `sz399006` — 创业板指
