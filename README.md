# 做市 MarketMaker

COINX 现货与 USDT 永续做市团队的公开协作仓库。用于核对接口、回放行情、评审策略和提出 API 改进。这里提供文档、脱敏观测和只读或离线示例，不含生产机器人代码或交易凭据。

**2026-12-15 核对结果**　当前内部机器人 0.1.6 使用经典现货 Open API 和永续 FAPI。做市参数版本 28。运行状态中有 9 个现货、6 个永续市场在双边报价。BTC 永续在本次 15 分钟样本中未观察到新成交，详情见[运行数据](docs/runtime.md)。

**2026-12-17 接口更新**　现货当前委托每页最多 1000 笔，`count` 返回当时的总数。下单可传 `clientOrderId`、`timeInForce` 和 `postOnly`，撤单支持 `client_order_id`。现货 `POST /api/amend_order` 和永续 `PUT /fapi/v1/order` 都会撤旧单、挂新单，新单有独立订单号。永续本方成交使用 `GET /fapi/v1/userTrades`。

**2026-12-18 改单保持同一订单号**　登记在做市改单白名单里的账户，现货 `POST /api/amend_order` 和永续 `PUT /fapi/v1/order` 改为原位改单：订单号不变，撮合一步完成改价改量，失败则原单不变（`-2023`）。名单外的账户仍是撤旧单、挂新单。

可查阅[现货](docs/spot.md)第 3 节和[永续](docs/perpetual.md)第 4、5 节的实测样本。FOK、改单半成功等边界场景未在线上复现。冰山单由网关分片执行（不是撮合内的原生冰山单），用法和限制见[冰山单](docs/iceberg.md)。

**团队接入**　拿到专用测试 Key 后，请从白名单出口运行[只读自检](docs/team-check.md)。无需向平台提供服务器登录权限。不要把密钥、签名、余额或真实订单贴进本仓库。

## 五分钟开始

直接在终端执行以下只读命令，无需账号或 API Key。

```sh
curl -fsS 'https://api.coinx.one/mmapi/v1/time'
curl -fsS 'https://api.coinx.one/api/v3/depth?symbol=BTCUSDT&limit=5'
curl -fsS 'https://api.coinx.one/fapi/v1/depth?symbol=BTCUSDT&limit=5'
```

第一条应返回毫秒时间戳 `serverTime`。后两条检查 `bids`、`asks` 及 `lastUpdateId`，有双边报价时买一应低于卖一。此处两种深度的数量均为 BTC。切换到合约原生 `/fmd` 深度时数量改为张。

| 想做什么 | 从这里开始 |
| --- | --- |
| 了解线上跑哪些品种、多久刷新、挂撤多少、实际成交多少 | [运行参数、性能与证据边界](docs/runtime.md) · [机器可读参数](data/runtime-2026-12-15.json) |
| 复现现货余额、挂单、撤单和回查 | [内部现货接口](docs/spot.md) · 经典表单签名 |
| 复现永续持仓、批量单、按 ID 撤余单 | [内部永续接口](docs/perpetual.md) · HMAC 查询串签名 |
| 在同一做市专户的现货与永续间划转 USDT | [资金划转、原单查询与幂等](docs/transfer.md) · [离线签名示例](examples/transfer_signing.py) |
| 币本位永续 `BTCUSD_PERP`（BTC 保证金，按张下单，`/dapi/v1`） | [币本位永续](docs/coin-margined.md) |
| 冰山单（现货和永续，网关分片执行） | [冰山单](docs/iceberg.md) |
| 测试期按指定价格打出一笔成交（上线前关闭） | [直接成交（测试期工具）](docs/direct-trade.md) |
| 资金费周期和费率、闭市开市、强制减仓（ADL）、全市场持仓和标签 | [风控接口](docs/risk.md) |
| 订阅行情、重建盘口、区分成交和委托 | [行情与数量换算](docs/market-data.md) · [公开样本](data/public-btc-2026-12-15.json) |
| 查配置字段、默认值、覆盖顺序与生效条件 | [70 个可调参数和 5 个只读字段](docs/parameters.md) |
| 团队另行申请外部接入、批量订单、断线撤单 | [专用做市网关](docs/gateway.md) · [COINX 交易 API 站](https://coinx.one/api-docs/) |
| 反馈建议 | [评审流程和优先问题](CONTRIBUTING.md) · [策略提案](https://github.com/bitwinex-dev/MarketMaker/issues/new?template=strategy.md) · [API 改进](https://github.com/bitwinex-dev/MarketMaker/issues/new?template=api.md) |

## 在本机复现

```sh
git clone https://github.com/bitwinex-dev/MarketMaker.git
cd MarketMaker
python3 -B examples/observe.py --samples 3
```

需要 Python 3.10+ 和 curl。脚本只向固定的 COINX 公开地址发 GET，输出当前可交易市场、BTC 过滤器、盘口有效样本数、p50/p95 和最近完整 15 分钟公开成交。默认每个市场取 3 个盘口样本，复核本次口径可用 `--samples 20`。只要有失败或时间窗可能截断，脚本以非零状态退出。统计窗口随运行时间滚动。

可选的 [WebSocket 示例](examples/depth_stream.py) 需要 Python 的 `websockets` 15.x。运行 `python3 -B examples/depth_stream.py`，在两条流分别确认订阅并读取快照后，各观察 60 秒。收到断档、错误或无更新时退出并提示复核。可在安装同一依赖后用 `python3 -B -m unittest discover -s examples` 做离线检查。

## 接入边界

- 看公开行情、提交提案无需交易权限。获取私有接口权限时，向平台单独确认产品、环境、调用来源和授权范围。不要在公开 Issue 提交凭证、出口地址、真实订单或专有策略。
- 做市定价依据指数与有效行情，报价结果通过交易网关和交易核心确认。只有成交明细可以证明发生了成交。评审优先看价差、可成交深度、库存风险和撤单可靠性。
- 公开仓库中的样本有采集日期。任何接入前均须重新读取交易规则、核实自身额度。生产变更由平台另行审批，合并文档不会下发参数。
