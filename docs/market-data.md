# 行情与数量换算

先用 REST 查交易规则，再用快照和同源增量维护本地簿。需要统计成交时，另订阅逐笔流并对照 REST。全市场行情无法证明某个账户的订单已经成交。

## 同一个 BTC 的不同表示

| 场景 | 现货 | USDT 永续 |
| --- | --- | --- |
| 通用公开接口 | `https://api.coinx.one/api/v3` | `https://api.coinx.one/fapi/v1` |
| 通用查询 | `BTCUSDT`，数量为 BTC | `BTCUSDT`，数量为 BTC |
| 原生快照 | [现货 100 档](https://coinx.one/smd/v1/depth?symbol=btcusdt&limit=100) | [永续 100 档](https://coinx.one/fmd/v1/depth?symbol=e_btcusdt&limit=100) |
| 原生深度 WS | `wss://ws.coinx.one/smd/v1/ws` | `wss://ws.coinx.one/fmd/v1/ws` |
| 原生深度数量 | 基础币 | 整张数 |
| 专用做市网关 | `btcusdt`，限价数量为 BTC | `E-BTC-USDT`，数量为整张 |
| 公开逐笔 WS | `wss://ws.coinx.one/kline-api/ws` | `wss://ws.coinx.one/futures-ws` |

当前 BTC 规则取自 [2026-12-15 的公开样本](../data/public-btc-2026-12-15.json)。实际操作前向相应基址请求 `GET /exchangeInfo`，在 `symbols[]` 中按 `symbol` 查找，不能默认第一项就是所需合约。仅处理 `TRADING`，有上架和账户限制时另按实际授权。

| 限价规则 | 现货 | 永续 |
| --- | ---: | ---: |
| 最小价格步长 USDT | 0.01 | 0.1 |
| 最小数量 BTC | 0.00001 | 0.001 |
| 数量步长 BTC | 0.00001 | 0.0001 |
| 最小名义额 USDT | 5 | 50，普通开仓 |
| 每张面值 BTC | 不适用 | 0.0001 |

**常见拒单示例**　假设限价为 44000，10 张等于 0.001 BTC，名义额只有 44 USDT。即使数量合规，仍未达到 50 USDT。按整张向上取整计算门槛为 12 张，名义额 52.8 USDT。计算门槛用于事前检查；若超出资金或策略预算，跳过并记录原因。不得自动扩大原始委托。

金额用精确十进制，ID 用无损整数或字符串。限价买入按价格步长向下对齐，卖出向上对齐，以免越过原报价。数量按允许步长向下对齐后重新检查最小及最大量、最小名义额、动态价格带与账户风险。

## 从快照接入增量

1. 发送对应的订阅 JSON，确认 `{"result":null,"id":1}`，暂存后续增量。再取同一市场的原生快照。快照的 `bids` 和 `asks` 为价量对，`lastUpdateId` 为基准序号，`E` 为毫秒时间。单侧为空时不允许基于该簿新增风险。
2. 丢弃 `u <= lastUpdateId` 的重复事件。其余事件校验 `s` 与当前市场一致、`U == 上一个 u + 1`、`u >= U`。现货一条对应一个序号，永续可覆盖连续多个序号。首个事件的前序号取快照值。
3. 对 `b` 和 `a` 相应价位设置绝对数量，数量 0 删档，原子应用整帧后才推进序号。收到 `resync`、断档、断线或无效盘口时丢弃本地簿，重新订阅并取快照。有限档位快照不能推断更深档位。
4. [只读示例](../examples/depth_stream.py) 为一次性检查，遇到异常退出。实际策略还需定义无更新超时、重连退避与恢复报价的条件。

现货请求

```json
{"method":"SUBSCRIBE","params":["btcusdt@depth"],"id":1}
```

永续请求

```json
{"method":"SUBSCRIBE","params":["e_btcusdt@depth"],"id":1}
```

## 逐笔、委托与成交归因

公开逐笔 WS 用独立连接，发送文本 JSON。现货示例如下，永续将两个 `btcusdt` 换成 `e_btcusdt` 并切换到永续地址。报价通道把 `_trade_ticker` 换为 `_ticker`。

```json
{"event":"sub","params":{"channel":"market_btcusdt_trade_ticker","cb_id":"btcusdt"}}
```

- 服务端业务帧为 gzip 二进制 JSON，收到 `ping` 时用文本 `pong` 原样带回数值。逐笔数据位于 `tick.data[]`，含 `id`、`price`、`vol`、`amount`、`side`、`ts`。心跳值用 UTC 秒，成交时间用 UTC 毫秒。
- 旧永续逐笔流的 `vol` 是张数，名义额应按价格 × 张数 × 面值计算。两端通用 REST `GET /trades?symbol=BTCUSDT&limit=1000` 返回的 `qty` 已是基础币，`quoteQty` 已是 USDT。按产品、品种、成交 ID 去重，不再乘面值。若历史窗口被截断，用 `/historicalTrades` 的 `fromId` 衔接，并核对时间覆盖。
- 个人委托流使用 `wss://ws.coinx.one/spot/ws/<listenKey>` 或 `wss://ws.coinx.one/futures-user/ws/<listenKey>`。现货票据来自 `POST /api/v3/userDataStream`，永续来自 `POST /fapi/v1/listenKey`，需 API Key 与获准来源，60 分钟有效，提前 PUT 续期。不要在公开样例中放入票据。重连后核查挂单、累计成交与账户快照。
- 仓库验证过两条原生深度流。逐笔流与个人流本次按实现核对，未用账户实际下单或核对私有成交。
