# 冰山单

现货和永续都可以下冰山单：订单总量里只有一部分（展示量）挂在盘口上，其余分片续挂。

## 1. 它是怎么执行的

**冰山单由网关分片执行，不是撮合引擎内的原生冰山单。**了解这一点才能正确使用：

1. 下单时，盘口上只挂出一张数量等于展示量的普通限价单（第一片）。
2. 这一片全部成交后，网关按同一价格挂出下一片，直到挂出的总数达到订单总量。网关大约每 0.4 秒检查一轮，所以两片之间有一小段空档。
3. 每一片都是一张独立的普通订单，有自己的订单号，在盘口里按挂出时间排队（续挂的一片排在同价位队尾）。

由此带来的行为：

- 隐藏部分不在盘口上，也**不预先冻结**资金或保证金。后面某一片挂出时如果余额、保证金不够或不满足下单规则，冰山单停下，状态 `STOPPED`，`reason` 写明原因。
- 每一片都要满足该市场的普通下单规则（精度、最小下单金额等）。
- 撤掉正在盘口上的那一片（用普通撤单接口），整张冰山单随之结束。
- 只挂单（`GTX` / `postOnly`）的某一片如果会吃单被撤，冰山单结束。
- 每一片的成交在普通的订单、成交查询和推送里以各自的订单号出现；整张冰山单的累计情况用下面的查询接口看。

## 2. 下单

只接受**限价单**，有效方式为 `GTC` 或只挂单；`IOC`、`FOK`、市价单带 `icebergQty` 会被拒绝。`icebergQty` 是展示量（币数量），必须大于 0 且小于订单总量。

### 永续

`POST /fapi/v1/order`（见[永续](perpetual.md)），在普通限价单参数上加 `icebergQty`：

| 参数 | 说明 |
| --- | --- |
| `quantity` | 订单总量 |
| `icebergQty` | 展示量 |

应答在普通下单应答上多三项，`orderId` 是第一片的订单号，`origQty` 是第一片的数量：

```json
{"orderId": 3606096666760790025, "origQty": "0.002", "icebergId": 1, "icebergQty": "0.002", "icebergTotalQty": "0.006"}
```

第一片已受理但冰山单登记失败时，应答带 `icebergError`，此时只有第一片这张普通订单，不会续挂。

不符合条件时：HTTP 400，`{"code": -1130, "msg": "icebergQty applies to LIMIT orders with timeInForce GTC or GTX."}`。

### 现货

经典接口 `POST /api/create_order`（见[现货](spot.md)），在限价单参数上加 `icebergQty`：

| 参数 | 说明 |
| --- | --- |
| `volume` | 订单总量 |
| `icebergQty` | 展示量 |

应答的 `data` 多 `iceberg_id`，`order_id` 是第一片的订单号：

```json
{"code": "0", "msg": "suc", "data": {"client_order_id": null, "iceberg_id": 2, "order_id": 42863372}}
```

登记失败时 `data` 带 `iceberg_error`，含义同上。

## 3. 查询和停止

现货和永续的冰山单共用下面两个接口，地址和签名与[永续接口](perpetual.md)相同（HMAC 查询串签名，`X-MBX-APIKEY`），用下单的同一个账户的密钥调用。

### 查询 `GET /fapi/v1/icebergOrders`

| 参数 | 说明 |
| --- | --- |
| `symbol` | 可选，如 `BTCUSDT` |
| `status` | 可选，`ACTIVE` 只看还在执行的 |
| `limit` | 可选，最多 200 |

返回数组，新的在前：

```json
[{"icebergId": 1, "product": "FUTURES", "symbol": "BTCUSDT", "side": "SELL", "positionSide": "LONG", "price": "45017.6",
  "origQty": "0.006", "icebergQty": "0.002", "placedQty": "0.006", "executedQty": "0.006", "slices": 3,
  "firstOrderId": "3606096666760790025", "workingOrderId": null, "status": "FILLED", "reason": "",
  "time": 1797560051802, "updateTime": 1797560056686}]
```

| 字段 | 说明 |
| --- | --- |
| `product` | `SPOT` 或 `FUTURES` |
| `origQty` / `icebergQty` | 总量 / 展示量 |
| `placedQty` | 已挂出的数量合计（含正在盘口上的一片） |
| `executedQty` | 已结束各片的成交数量合计；正在盘口上的一片的部分成交要等它结束才计入 |
| `slices` | 已挂出的片数 |
| `workingOrderId` | 正在盘口上的一片的订单号；没有时为 `null` |
| `status` | `ACTIVE` 执行中；`CANCELLING` 正在停止；`FILLED` 全部成交；`CANCELLED` 已停止（主动停止，或正在挂的一片被撤）；`STOPPED` 后续一片挂不出去而停下；`REJECTED` 未生效 |
| `reason` | 停下的原因 |

### 停止 `DELETE /fapi/v1/icebergOrder`

带 `icebergId`，或带 `orderId`（第一片的订单号）。应答 `{"icebergId": 3, "status": "CANCELLING"}`；网关在下一轮撤掉盘口上的那一片并把状态改为 `CANCELLED`，已成交的部分不受影响。冰山单已结束时回 HTTP 400、`-2011`。

## 4. 线上实测（2026-12-18，内部做市账户）

- 永续 BTCUSDT 总量 0.006、展示 0.002，现货 BTCUSDT 总量 0.003、展示 0.001：各三片依次挂出并全部成交，状态 `FILLED`。
- 挂在远离市价处的现货、永续冰山单各一张，分别按 `icebergId` 和 `orderId` 停止：状态 `CANCELLED`，盘口上的一片已撤。
- `IOC` 带 `icebergQty` 被拒（`-1130`）。
- 没有复现：后续一片被拒而停下（`STOPPED`）。
