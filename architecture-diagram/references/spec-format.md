# diagram.json 格式

只写“画什么”。不要写坐标、宽高、颜色，`build.py` 会拒绝这些字段。

## 完整示例

```json
{
  "title": "订单服务架构",
  "layers": [
    {
      "name": "调用方",
      "nodes": [
        { "id": "web", "label": "Web 前端", "kind": "client" }
      ]
    },
    {
      "name": "接入层",
      "nodes": [
        { "id": "api", "label": "orders 路由", "note": "FastAPI，鉴权和参数校验", "kind": "service" }
      ]
    },
    {
      "name": "业务层",
      "nodes": [
        { "id": "svc", "label": "下单服务", "note": "库存扣减、价格计算", "kind": "core" },
        { "id": "mq", "label": "消息队列", "kind": "external" }
      ]
    },
    {
      "name": "数据层",
      "nodes": [
        { "id": "db", "label": "MySQL", "kind": "store" }
      ]
    }
  ],
  "edges": [
    { "from": "web", "to": "api", "label": "HTTPS" },
    { "from": "api", "to": "svc" },
    { "from": "svc", "to": "db", "label": "读写订单" },
    { "from": "svc", "to": "mq", "label": "下单事件", "async": true }
  ]
}
```

## 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `title` | 是 | 图的标题 |
| `layers` | 是 | 从上到下的层。第一层是调用方，越往下越靠近存储 |
| `layers[].name` | 是 | 层名，显示在左侧 |
| `layers[].nodes[].id` | 是 | 唯一，只在 edges 里引用，不显示 |
| `layers[].nodes[].label` | 是 | 节点名，12 个字以内 |
| `layers[].nodes[].note` | 否 | 一行职责说明，20 个字以内 |
| `layers[].nodes[].kind` | 否 | `client` / `service`（默认）/ `core` / `store` / `external` |
| `edges[].from` / `to` | 是 | 调用方指向被调用方 |
| `edges[].label` | 否 | 协议或动作，6 个字以内 |
| `edges[].async` | 否 | `true` 画虚线，表示异步（消息、事件、回调） |
| `keep_order` | 否 | `true` 时按你写的顺序摆节点；默认脚本会重排同层节点来减少连线交叉 |

## kind 怎么选

- `client`：从外面调用这个系统的人或程序（浏览器、App、命令行、其他团队的服务）
- `service`：仓库里我们自己写的模块
- `core`：这张图要强调的模块，最多 2 个
- `store`：数据库、缓存、文件存储
- `external`：第三方服务（大模型 API、支付、短信、对象存储）
