# 币本位永续（`/dapi/v1`）

2026-12-26 上架第一张币本位（反向）永续 `BTCUSD_PERP`。它用 BTC 做保证金和结算，接口在 `/dapi/v1`，和 U 本位的 `/fapi/v1` 分开。

## 1. 产品和单位

| 项目 | 值 |
| --- | --- |
| 合约 | `BTCUSD_PERP`（请求里写 `BTCUSD` 也可以，应答一律是 `BTCUSD_PERP`，并带 `pair = BTCUSD`） |
| 面值 | 每张 100 USD |
| 报价 / 保证金 / 结算 | USD / BTC / BTC |
| 数量 | 整数张，不接受小数。所有接口里的数量都是张 |
| 价格步长 | 0.1 USD（以 `exchangeInfo` 为准） |
| 保证金模式 | 只有逐仓 |
| 委托类型 | 只有限价：`GTC`、`IOC`、`FOK`、`GTX`（只挂单） |
| 持仓模式 | 双向，`positionSide` 必填 `LONG` 或 `SHORT` |
| 杠杆 | 1 到 20 的整数；该合约有持仓或未成交委托时不能调 |
| 资金费 | 测试期每小时结算一次 |

金额都是字符串，单位 BTC，最多 16 位小数。一笔成交的 BTC 价值 = 张数 × 100 ÷ 成交价；保证金和手续费向上取整，盈亏向下取整。

未实现盈亏 = 方向 ×（开仓成本 − 张数 × 100 ÷ 标记价），做多方向为 +1、做空为 −1，开仓成本 = 各笔开仓的 张数 × 100 ÷ 成交价 之和。

买入开仓的委托按「委托价 × 0.8」冻结保证金（成交价越低每张占用的 BTC 越多），成交时按成交价转入持仓保证金，多冻的退回。

## 2. 接入

地址、API Key、签名、时间窗、IP 名单、限流都和 `/fapi/v1` 相同（见[永续](perpetual.md)），只是路径换成 `/dapi/v1`。

`/fapi` 不提供这张合约：在 `/fapi` 里写 `BTCUSD`、`BTCUSD_PERP` 一律返回 `-1121`（`data.reason = INVERSE_USE_DAPI`）。风控接口 `/fapi/v1/risk/*`、直接成交 `/fapi/v1/print/*`、冰山单对它同样拒绝。

保证金是合约账户里的 BTC，和 USDT 保证金账户分开，不合计。[资金划转](transfer.md)里的 API 划转目前只支持 USDT；BTC 要在网页的划转里从现货账户划到合约账户，或者请平台代为划入。

## 3. 接口

| 方法和路径 | 说明 |
| --- | --- |
| `GET /dapi/v1/ping`、`/time` | 连通和服务器时间（UTC 毫秒） |
| `GET /dapi/v1/exchangeInfo` | 合约规格：`contractSize`、`quantityUnit`、`marginAsset`、`orderTypes`、`maxLeverage`、价格和数量规则 |
| `GET /dapi/v1/depth` | 盘口，数量是张 |
| `GET /dapi/v1/trades` | 最近成交：`qty` 张，`baseQty` 折合 BTC |
| `GET /dapi/v1/klines` | K 线：第 6 列成交量是张，第 8 列成交额是 BTC |
| `GET /dapi/v1/ticker/24hr` | `volume` 张，`baseVolume` BTC；没有 `quoteVolume` |
| `GET /dapi/v1/premiumIndex`、`/fundingRate`、`/ticker/price` | 标记价、指数价、资金费率、最新价 |
| `POST /dapi/v1/order` | 下限价单。必填 `symbol`、`side`、`positionSide`、`type=LIMIT`、`timeInForce`、`quantity`（张）、`price`；可带 `newClientOrderId` |
| `DELETE /dapi/v1/order` | 撤单，`orderId` 或 `origClientOrderId` |
| `GET /dapi/v1/order`、`/openOrders`、`/allOrders` | 委托查询。`origQty`、`executedQty` 是张，`cumBase` 是已成交部分的 BTC 价值，没有 `cumQuote` |
| `GET /dapi/v1/userTrades` | 本人成交：`qty` 张、`baseQty` BTC，`commission` 是 BTC。`realizedPnl` 为空（和 `/fapi/v1/userTrades` 一样），已实现盈亏看 `income` 的 `REALIZED_PNL` |
| `GET /dapi/v1/positionRisk` | 持仓：`positionAmt` 是带符号的张数（空仓为负），金额都是 BTC |
| `GET /dapi/v1/account`、`/balance` | BTC 保证金账户 |
| `POST /dapi/v1/leverage` | 调整杠杆 |
| `GET /dapi/v1/income` | BTC 账户的资金流水（`REALIZED_PNL`、`FUNDING_FEE`、`COMMISSION`、`TRANSFER` 等） |

平仓：`positionSide=LONG` 的 `SELL` 是平多，`positionSide=SHORT` 的 `BUY` 是平空；不接受 `reduceOnly`。

## 4. 没有的功能

市价单、条件单和止盈止损、冰山单、按金额下单、改单（`PUT`）、批量下单、全部撤单、全仓、调整逐仓保证金。撤单只能逐张按订单号撤。

## 5. 拒绝码

拒绝时 HTTP 400，`data.reason` 说明是哪一条。

| 情况 | `code` | `data.reason` |
| --- | --- | --- |
| 市价单 | -1116 | `INVERSE_NO_MARKET_ORDERS` |
| 条件单类型 | -1116 | `INVERSE_NO_TRIGGER_ORDERS` |
| 其他类型 | -1116 | `INVERSE_LIMIT_ONLY` |
| 带止盈止损参数 | -1106 | `INVERSE_NO_TP_SL` |
| 带 `icebergQty` | -1106 | `INVERSE_NO_ICEBERG` |
| 按金额下单 | -1106 | `INVERSE_NO_AMOUNT_ORDERS` |
| 带 `reduceOnly`，或 `positionSide` 不是 `LONG` / `SHORT` | -1106 / -4061 | `INVERSE_HEDGE_MODE` |
| 数量不是整数张 | -1111 | `INVERSE_WHOLE_CONTRACTS` |
| 价格不合步长、超出范围或偏离标记价 | -1013 | `PRICE_FILTER`、`PERCENT_PRICE` |
| 张数超出规则 | -1013 | `LOT_SIZE` |
| 杠杆不在 1 到 20 | -4028 | `INVERSE_LEVERAGE_RANGE` |
| 有持仓或未成交委托时调杠杆 | -4047 | `INVERSE_LEVERAGE_LOCKED` |
| 买入开仓时没有新鲜的标记价，或委托价 × 0.8 高于价格带下沿 | -4024 | `INVERSE_NO_PRICE_FLOOR` |
| 切全仓 | -4168 | `INVERSE_ISOLATED_ONLY` |
| 改单 | -4000 | `INVERSE_NO_AMEND` |
| 批量、全部撤单、调整保证金等 | -4000 | `INVERSE_ENDPOINT_NOT_AVAILABLE` |
| 在 `/fapi` 里使用该合约 | -1121 | `INVERSE_USE_DAPI` |

## 6. 个人推送

沿用 `/fapi/v1/listenKey` 的同一条连接。账户更新按保证金币各发一条 `ACCOUNT_UPDATE`：USDT 的一条和以前一样；BTC 的一条 `B` 里只有 `a = "BTC"`、`P` 里只有该合约的持仓。该合约的事件里 `s` 是 `BTCUSD_PERP`，并带 `ma`（保证金币）；`q`、`l`、`z`、`pa` 是张，`n`、`rp` 等金额是 BTC。

## 7. 平台自己的做市

平台在这张合约上跑着一个内部机器人（一个账户双边挂单，另一个账户随机吃单），用的就是上面这组接口。

## 市价单（12 月 26 日起）

`POST /dapi/v1/order` 接受 `type=MARKET`，不带 `price` 和 `timeInForce`。它按「立即成交否则撤销」处理，价格上限（买）或下限（卖）是标记价乘以合约价格带的边界，带内吃不完的部分撤销。应答里 `type` 是 `MARKET`，`price` 是那条保护价。条件单、止盈止损仍不支持。
