# 团队专用 Key 接入自检

在已登记固定公网出口的服务端操作。公网入口为 `https://api.coinx.one`，无需登录交易所内网机器。现货 v3 与 USDT 永续 FAPI 使用各自产品的账户权限，另行开通的专用网关和内网经典接口不在本自检范围内。

1. 让运行时密钥管理器向自检进程注入 `COINX_API_KEY` 和 `COINX_API_SECRET`。机器时间应同步 UTC。不要把值写进仓库、终端历史或日志。
2. 在仓库根目录执行 `python3 -B examples/team_check.py`。程序只对固定 HTTPS 主机发起两次 GET，不跟随重定向，不显示订单、密钥、完整请求或签名，不下单和撤单。
3. 现货查询用 `GET /api/v3/openOrders`，永续查询用 `GET /fapi/v1/openOrders`，都指定 `symbol=BTCUSDT`。两边各自返回数组即为读取成功，空数组同样有效。读取成功不能证明资金充足或有写权限。
4. 只回传产品名、UTC 时间、HTTP 状态和业务码。出现 `-2015` 时核对实际 NAT 出口、密钥状态、产品权限和合约子账户。出现 `-1021` 时先校时，`-1022` 时核对签名输入。单侧失败时先停在读取阶段。

签名使用 `X-MBX-APIKEY` 头，先对 URL 编码后的查询串原文做 HMAC-SHA256，再附小写十六进制 `signature`。切换 IP 或停用前须先暂停策略并核对剩余挂单，已有挂单不会随密钥自动撤销。

现货与永续之间的 [USDT 资金划转](transfer.md) 需要独立授权。签名包含方法和路径，和上面的只读查询不同。自检脚本不会调动资金。

## 新交易对和划转权限自检

以 XRPUSDT 为例，在已登记出口执行以下只读检查。

```sh
python3 -B examples/team_check.py --symbol XRPUSDT --check-transfer
```

前两项检查指定交易对的现货、永续挂单查询。第三项只查询一个随机新编号，预期服务端返回同一编号、`found=false` 和 `state=unknown`，程序输出 `transfer 200 OK`。命令不提交订单或划转。三项通过仅代表读取路径可用，写入还受实时账户状态、额度及交易规则限制。

首次报价前，两个深度接口可返回空买卖盘。没有首笔成交时，现货最新价可能返回 `503 / -1001`。先读取两端 `exchangeInfo`，用经校验的外部现货行情和 `GET /fapi/v1/premiumIndex?symbol=XRPUSDT` 的指数价交叉核对。报价过旧、有偏差或行情异常时暂停报价，禁止用自成交生成价格。永续下单的 `quantity` 以基础币计，按 `LOT_SIZE.stepSize` 对齐。
