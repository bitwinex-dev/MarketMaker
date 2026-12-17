# 直接成交（测试期工具）

**只在测试期提供。** 平台在后台有一个总开关，正式上线前关闭；关闭后本页全部接口回 403。请不要让正式策略依赖它。

用途：做市研究需要在指定价格打出一笔成交，观察它在公开成交、K 线、成交量和最新价上的表现。

## 1. 它实际做了什么

一次调用 = 平台登记的两个内部做市账户之间，按你给的 `price` 真实成交一笔：

1. 一个账户在 `price` 挂一张只挂单（maker only）；
2. 另一个账户用同样数量的 IOC 单把它吃掉；
3. 挂单如有剩余立即撤销。

因为是真实成交，它自动出现在公开成交、K 线、24 小时成交量和最新价里，和普通成交没有区别。两个账户一买一卖，合计持仓不变。手续费按两个账户各自的费率收。

由此带来的限制：

- **`price` 必须严格在当前买一和卖一之间。** 等于或越过买一、卖一都会被拒绝（`PRICE_NOT_INSIDE_SPREAD`）。因此它不能把价格打到盘口之外；要移动价格，先用普通委托把盘口移过去。
- 价差只有一个最小价位时没有可用价格。
- 两个账户要有足够的余额（现货）或保证金（永续），否则挂单或吃单被拒，原因在 `result` 里。
- 两张订单都要满足该市场的普通下单规则（精度、最小下单金额等）。永续里，挂单或吃单一方如果没有可平的反向持仓就是开仓单，要满足开仓的最小金额，否则被拒（例如 `RESTING_ORDER_REFUSED ORDER_MIN_ORDER_BALANCE`）。
- 每笔大约需要 0.1–0.5 秒，批量是逐条执行。

## 2. 接口

地址和签名与[永续接口](perpetual.md)相同（HMAC 查询串签名，`X-MBX-APIKEY`）。现货的直接成交也走这一组地址。

| 接口 | 说明 |
| --- | --- |
| `POST /fapi/v1/print/spot/trade` | 现货一笔 |
| `POST /fapi/v1/print/spot/trades` | 现货批量 |
| `POST /fapi/v1/print/futures/trade` | 永续一笔 |
| `POST /fapi/v1/print/futures/trades` | 永续批量 |

单笔参数：

| 参数 | 说明 |
| --- | --- |
| `symbol` | 如 `BTCUSDT`；永续也接受 `E-BTC-USDT` |
| `price` | 十进制字符串，不带符号和指数 |
| `quantity` | 币的数量。永续必须折合整数张 |
| `side` | 吃单方向，`BUY` 或 `SELL`，决定公开成交里显示的主动方向 |
| `clientTradeId` | 1–36 位，`A-Za-z0-9._:/-`。幂等键 |

批量参数：`symbol` 和 `trades`。`trades` 是 JSON 数组的字符串，1–50 条，每条含 `price`、`quantity`、`side`、`clientTradeId`，同一批内 `clientTradeId` 不能重复。逐条执行，互不影响，一条被拒不影响其他条。

## 3. 应答

```json
{
  "clientTradeId": "p-1797515000",
  "ok": true,
  "result": "DONE",
  "symbol": "BTCUSDT",
  "price": "45486.3",
  "quantity": "0.001",
  "side": "BUY",
  "executedQty": "0.001",
  "restingOrderId": "3605315463749255169",
  "takingOrderId": "3605315463749255170",
  "time": 1797515000123
}
```

批量应答为 `{"symbol": "...", "results": [ ... ]}`，每条同上；批量始终回 HTTP 200，逐条看 `ok`。单笔成功回 200，被拒回 400（应答体相同，`ok` 为 `false`）。

`result` 的取值：

| 值 | 含义 |
| --- | --- |
| `DONE` | 已执行，实际成交量看 `executedQty` |
| `PRICE_NOT_INSIDE_SPREAD` | 价格不在买一卖一之间，没有成交 |
| `BOOK_UNREADABLE` | 读不到当前盘口，没有成交，可重试（换新的 `clientTradeId`） |
| `QUANTITY_NOT_WHOLE_CONTRACTS` | 永续数量不是整数张 |
| `RESTING_ORDER_REFUSED <原因>` | 挂单被拒（余额、保证金、精度、最小金额等） |
| `RESTING_ORDER_NOT_ON_BOOK` | 挂单没有及时进入盘口，已撤 |
| `TAKING_ORDER_REFUSED <原因>` | 吃单被拒，挂单已撤 |

## 4. 幂等

同一把密钥的账户用同一个 `clientTradeId` 再次提交，不会再成交，返回第一次的结果并带 `"duplicate": true`。被拒的请求也占用这个 `clientTradeId`，重试请换新的。

## 5. 权限与错误

| 情况 | 应答 |
| --- | --- |
| 总开关关闭 | 403，`-2015`，`Direct trades are switched off.` |
| 账户不在调用名单 | 403，`-2015`，`This API key has no direct-trade permission.` |
| 参数不合法 | 400，`-1130`，`msg` 写明哪个参数 |
| 交易对不存在 | 400，`-1121` |

每次调用平台都留有记录（调用账户、参数、结果、两张订单号）。

## 6. 线上核对（2026-12-17）

在 BTCUSDT 上用内部做市账户实测：永续和现货单笔成交并出现在公开成交里；重复 `clientTradeId` 返回原结果且不再成交；盘口之外的价格被拒；批量逐条执行、一条被拒不影响其他条。
