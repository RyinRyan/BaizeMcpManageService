# BaizeMcpManageService 用户使用指导

## 1. 使用场景

本服务将现有 HTTP API 转换为 MCP Tool，并通过 MCP Server 对外提供工具发现和调用能力。适用于已有 REST API、希望供 Agent 或 MCP Client 使用的场景。

基本流程：

```mermaid
flowchart LR
    A[准备 HTTP API] --> B[编写 OpenAPI JSON]
    B --> C[注册 Tool]
    C --> D[创建 MCP Server 并关联 Tool]
    D --> E[配置 MCP Client]
    E --> F[发现并调用工具]
```

## 2. 使用前准备

- 确认服务已启动，默认地址为 `http://127.0.0.1:8000`。
- 打开 `http://127.0.0.1:8000/docs` 查看管理接口。
- 准备用户标识，管理 API 通过 `x-user-id` 请求头传递。
- 确认 MCP 服务所在机器能够访问目标 HTTP API，且具备所需的网络及调用权限。

以下示例使用 Linux/Git Bash 的 curl 语法。Windows PowerShell 可使用后文的文件方式。示例域名、用户及 UUID 均需替换为实际值。

## 3. OpenAPI 文档格式（必读）

### 3.1 导入格式要求

推荐使用 **OpenAPI 3.0.3 + JSON**。当前导入器检查 OpenAPI 3.x，但具体文档仍须能够通过 FastMCP 编译。

调用 `POST /api_mkt/tool` 时，Content-Type 必须使用 `application/json`，请求体直接为完整的 OpenAPI JSON 对象。

| 字段 | 要求 |
| --- | --- |
| openapi | 字符串，推荐固定为 "3.0.3"，不支持 Swagger 2.0 |
| info.title | 非空，文档名称 |
| info.version | API 版本，按 OpenAPI 规范填写 |
| servers[0].url | 绝对 HTTP(S) 基础地址；当前实现使用首个 server |
| paths | 接口路径及操作，至少包含一个操作 |
| operationId | 每个操作必须提供且在文档内唯一；用于 MCP Tool 名称，建议英文、数字及下划线 |
| summary / description | 建议清晰描述工具用途及适用场景 |
| parameters | Header、Query、Path 等参数的名称、位置、类型及必填约束 |
| requestBody | POST 等操作的请求体，JSON 请求使用 content.application/json.schema |
| responses | 按 OpenAPI 规范定义响应状态码及结构 |
| components / $ref | 可复用 Schema；引用必须为文档内可解析的 JSON Pointer，不能引用外部文件 |

HTTP 方法使用小写，例如 get、post。导入器逐个操作生成 Tool，因此一个文档可以注册多个 Tool，但更新单个 Tool 时文档必须恰好包含一个操作。

**错误格式：**

```json
{
  "name": "Example API",
  "spec": {
    "openapi": "3.0.3"
  }
}
```

不要添加 name/spec 等额外包装，不要提交 JSON 字符串或直接粘贴 YAML 到 application/json 请求体。已有 YAML 文档可先转换为 JSON 对象。

### 3.2 从 HTTP 请求转换为 OpenAPI

假设目标接口是一个漏洞指导查询 API（以下为脱敏示例）：

```bash
curl -X POST 'https://api.example.com/vuln/guide/query' \
  -H 'X-HW-APPKEY: <YOUR_APPKEY>' \
  -H 'X-HW-ID: <YOUR_APP_ID>' \
  -H 'Content-Type: application/json' \
  -d '{"vulnId":"CVE-2026-23111"}'
```

将以下内容保存为 `vuln-guide.openapi.json`（UTF-8）：

```json
{
  "openapi": "3.0.3",
  "info": {
    "title": "Vulnerability Check Guide API",
    "description": "根据漏洞编号查询修复指导信息",
    "version": "1.0.0"
  },
  "servers": [
    {
      "url": "https://api.example.com"
    }
  ],
  "paths": {
    "/vuln/guide/query": {
      "post": {
        "operationId": "queryVulnCheckGuide",
        "summary": "查询漏洞修复指导",
        "description": "输入漏洞编号，查询对应的修复指导。",
        "parameters": [
          {
            "name": "X-HW-APPKEY",
            "in": "header",
            "required": true,
            "description": "目标 API 的应用认证密钥",
            "schema": {"type": "string"}
          },
          {
            "name": "X-HW-ID",
            "in": "header",
            "required": true,
            "description": "目标 API 的应用标识",
            "schema": {"type": "string"}
          }
        ],
        "requestBody": {
          "required": true,
          "content": {
            "application/json": {
              "schema": {
                "type": "object",
                "required": ["vulnId"],
                "properties": {
                  "vulnId": {
                    "type": "string",
                    "description": "漏洞编号",
                    "example": "CVE-2026-23111"
                  }
                }
              }
            }
          }
        },
        "responses": {
          "200": {
            "description": "查询成功",
            "content": {
              "application/json": {
                "schema": {
                  "type": "object",
                  "additionalProperties": true
                }
              }
            }
          }
        }
      }
    }
  }
}
```

实际使用时替换 servers.url、paths、认证参数和响应定义。示例没有真实响应样本，故未虚构响应字段；正式接入应按真实 API 契约补齐。

### 3.3 参数定义方法

| HTTP 请求中的内容 | OpenAPI 位置 |
| --- | --- |
| URL 基础地址 | servers[0].url |
| 接口路径 | paths 的键 |
| HTTP Method | paths 下的 get/post 等 |
| URL 查询参数 | parameters，in: query |
| 路径变量（如 /items/{id}） | parameters，in: path，required: true |
| 请求头 | parameters，in: header |
| JSON Body | requestBody.content.application/json.schema |
| 请求是否必填 | requestBody.required |
| Body 字段是否必填 | schema.required 数组 |

例如 GET /items/{id}?detail=true 的参数可以写为：

```json
[
  {"name":"id","in":"path","required":true,"schema":{"type":"string"}},
  {"name":"detail","in":"query","required":false,"schema":{"type":"boolean"}}
]
```

不要将真实密钥放入 example、default、description 或文档中。当前示例将认证 Header 声明为工具参数，实际生成的输入字段以 Tool 的 input_schema 和 MCP list_tools 为准。服务端自动注入上游认证密钥不是本文假定已实现的能力。敏感凭据不应暴露给模型、调用日志或公共代码仓。

## 4. 注册 MCP Tool

先检查文件是否为合法 JSON：

```bash
python -m json.tool vuln-guide.openapi.json
```

执行导入：

```bash
curl -X POST 'http://localhost:8000/api_mkt/tool' \
  -H 'accept: application/json' \
  -H 'x-user-id: YOUR_USER_ID' \
  -H 'Content-Type: application/json' \
  --data-binary @vuln-guide.openapi.json
```

Windows PowerShell：

```powershell
curl.exe -X POST "http://localhost:8000/api_mkt/tool" `
  -H "accept: application/json" `
  -H "x-user-id: YOUR_USER_ID" `
  -H "Content-Type: application/json" `
  --data-binary "@vuln-guide.openapi.json"
```

也可直接在 Swagger UI 的 Request body 中粘贴第 3.2 节的完整 JSON。

成功时 HTTP 201，业务 code 为 200，data 为 Tool 数组。保存其中对应 Tool 的 id（UUID），后续创建 Server 使用该 ID，而非 operationId。

工具名称（operationId）在市场工具中唯一。导入的 operationId 已被其他工具使用时返回 400，message 为「[duplicate name] MCP工具名称已存在，请更换名称后重试」；同一作者用相同的 base_url、path、method 重新导入则更新原工具，不会报重名。

查询 Tool：

```bash
curl 'http://localhost:8000/api_mkt/tool/TOOL_UUID' -H 'x-user-id: YOUR_USER_ID'
```

重点检查 name、base_url、path、method、input_schema、output_schema。

## 5. 创建 MCP Server

```bash
curl -X POST 'http://localhost:8000/api_mkt/servers' \
  -H 'x-user-id: YOUR_USER_ID' \
  -H 'Content-Type: application/json' \
  -d '{
    "name": "vuln-guide",
    "description": "漏洞修复指导工具集",
    "endpoint": "/vuln-guide",
    "tool_list": ["REPLACE_WITH_TOOL_UUID"]
  }'
```

| 字段 | 含义 |
| --- | --- |
| name | Server 名称 |
| description | Server 用途 |
| endpoint | Server 路径，建议以 / 开头并使用独立名称 |
| tool_list | 已注册 Tool 的 UUID 数组，可关联多个工具 |

成功时 HTTP 201，data 返回 Server 信息，记录 id 并检查 tools_count。

查询关联工具：

```bash
curl 'http://localhost:8000/api_mkt/servers/SERVER_UUID' -H 'x-user-id: YOUR_USER_ID'
```

## 6. MCP Client 接入及验证

Market Server 使用 Streamable HTTP，地址为：

```text
http://localhost:8000/market/mcp/vuln-guide
```

即 /market/mcp + 创建时的 endpoint，而非管理 API 地址。下面是常见 MCP Client 的配置示意，具体字段名以客户端为准：

```json
{
  "mcpServers": {
    "vuln-guide": {
      "type": "http",
      "url": "http://localhost:8000/market/mcp/vuln-guide"
    }
  }
}
```

使用本项目依赖中的 FastMCP Client 做本机验证，复用集成测试的代理处理方式：

```python
import asyncio
import httpx2
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

def factory(headers=None, auth=None, timeout=None, **kwargs):
    kwargs.setdefault("timeout", timeout if timeout is not None
                      else httpx2.Timeout(30.0, read=300.0))
    return httpx2.AsyncClient(headers=headers, auth=auth,
                              trust_env=False, **kwargs)

async def main():
    transport = StreamableHttpTransport(
        "http://127.0.0.1:8000/market/mcp/vuln-guide",
        httpx_client_factory=factory,
    )
    async with Client(transport) as client:
        for tool in await client.list_tools():
            print(tool.name, tool.inputSchema)

asyncio.run(main())
```

检查发现的工具是否包含 queryVulnCheckGuide，核对实际输入 Schema 后使用 client.call_tool("queryVulnCheckGuide", arguments) 调用。arguments 按真实 Schema 填写；不要打印真实认证值。验证应同时检查调用结果和目标 API 响应。trust_env=False 用于本机直连测试，远程环境应遵循实际网络代理要求。

## 7. 日常管理

所有下列 Market 管理接口均需 x-user-id。

| 操作 | Method | URL |
| --- | --- | --- |
| 导入 Tool | POST | /api_mkt/tool |
| 查询 Tool 列表 | GET | /api_mkt/tool |
| 查询 Tool 详情 | GET | /api_mkt/tool/{tool_id} |
| 更新 Tool | PUT | /api_mkt/tool/{tool_id} |
| 删除 Tool | DELETE | /api_mkt/tool/{tool_id} |
| 创建 Server | POST | /api_mkt/servers |
| 查询 Server 列表 | GET | /api_mkt/servers |
| 查询 Server 详情 | GET | /api_mkt/servers/{server_id} |
| 更新 Server | PUT | /api_mkt/servers/{server_id} |
| 删除 Server | DELETE | /api_mkt/servers/{server_id} |

列表支持 filter、author、page、size、sort_by、sort_order。更新 Tool 直接提交包含一个 operation 的完整 OpenAPI JSON，只有作者可以更新。更新 Server 可传 name、description、endpoint、tool_list；如需修改工具绑定，传入期望的完整 UUID 数组，空数组表示解绑全部。删除 Server 不会删除独立 Tool；删除 Tool 可能解除现有 Server 的关联，操作前应确认影响范围。

Market 工具与绑定从数据库动态读取，正常更新无需为每个 Server 重启进程；修改后应重新执行 list_tools 验证。

## 8. 白泽应用接入（区别于 Market）

白泽应用不是通过 OpenAPI JSON 导入，而是通过 POST /bz_router/tool 注册，携带 x-user-id：

```json
{
  "path": "/workflows/run",
  "operationId": "exampleWorkflow",
  "appId": "REPLACE_WITH_APP_ID",
  "description": "示例工作流",
  "properties": {
    "city": {"type": "string", "required": true}
  }
}
```

运行入口为 /baize/mcp，发现和调用工具依赖 x-user-id、x-app-id 以及应用订阅关系；匿名发现返回空列表是预期行为。删除使用 DELETE /bz_router/tool/{app_id}。白泽应用调用凭据由运行时查询，不应混同于 Market 上游认证参数。operationId 已注册时返回 409，message 为「[duplicate name] MCP工具名称已存在，请更换名称后重试」。

## 9. 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 422 OpenApi文档格式不正确 | 检查请求体根节点是否为完整 OpenAPI 对象、版本、info.title、servers、operationId、内部引用；查看服务端解析日志 |
| 422 参数校验失败 | 检查 UUID、JSON 格式和接口必填参数 |
| 400 创建 Server 失败 | 检查 tool_list 中的 UUID 是否存在；结合响应确认具体原因 |
| 400 / 409 [duplicate name] MCP工具名称已存在，请更换名称后重试 | 工具名称（operationId）已被占用：导入时换一个 operationId，或对同一作者、同一地址的工具直接重新导入以更新 |
| 403 | 检查资源归属、用户身份以及目标 API 认证；区分管理 API 与上游返回 |
| MCP 入口 404 | 核对 /market/mcp + endpoint，确认 Server 已创建且未删除 |
| MCP initialize 失败 | 检查入口、服务端日志及本机代理；本机测试可使用 trust_env=False |
| list_tools 为空 | 检查 Server 的工具绑定；白泽入口还需检查订阅及身份请求头 |
| call_tool 失败 | 检查工具输入 Schema、上游网络、认证、请求体及实际响应 |

## 10. 接入验收

- [ ] OpenAPI JSON 导入返回 HTTP 201。
- [ ] Tool 名称和请求参数与原接口一致。
- [ ] Server 创建成功，关联工具数量正确。
- [ ] MCP Client 初始化及 list_tools 成功。
- [ ] call_tool 实际调用目标 HTTP API 并返回符合预期的结果。
- [ ] 日志及文档中无真实密钥。

本指导依据当前仓库管理路由、Server Schema、OpenAPI 导入器、MCP Runtime 及 market_acceptance 集成测试编写。示例为脱敏模板，不代表已对示例上游地址执行真实调用。
