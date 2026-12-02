# 需求设计：同名 MCP 工具的创建校验与错误信息

| 项 | 内容 |
|---|---|
| 状态 | 已实现，待提交 |
| 日期 | 2026-12-02（Asia/Shanghai） |
| 基线提交 | 59befe9 |
| 关联验证记录 | docs/verify/duplicate-tool-name.md |

## 1. 背景与需求

用户反馈：创建同名工具时，预期返回「MCP工具名称已存在，请更换名称后重试」，实际没有拿到这条信息。

复现（基线代码，`ToolService` 直连内存数据库，OpenAPI 编译走真实 FastMCP）：

| 场景 | 基线行为 |
|---|---|
| `POST /api_mkt/tool`，operationId 与已有工具同名，`path` 不同 | 201，`t_mcp_tool` 新增一行同名记录，没有任何提示 |
| `POST /api_mkt/tool`，同名且 `base_url`、`path`、`method` 与已有工具一致，作者相同 | 视为重新导入，更新原记录（既有设计，保留） |
| 同一文档内两个 operation 的 operationId 相同 | 编译阶段抛 `ValueError`，422「OpenApi文档格式不正确」（文档非法，保留） |
| `PUT /api_mkt/tool/{tool_id}` 把工具改名为已有工具的名称 | 201，产生同名记录 |
| `POST /bz_router/tool` 重复 operationId | 409，`Tool name already registered` |

需求：创建同名工具时返回「MCP工具名称已存在，请更换名称后重试」。

## 2. 目标与非目标

目标：

- 市场工具导入时，新工具的名称已被其他工具使用则拒绝，返回统一文案。
- 通过导入「改名」或 `PUT` 更新把工具改成已有名称时同样拒绝，避免绕过创建校验。
- 白泽工具重复注册时返回同一文案，两个创建入口口径一致。

非目标：

- 不改表结构，不给 `t_mcp_tool.name` 加唯一约束（生产库 DDL 需单独评审，且历史数据可能已有同名记录）。
- 不改变「同一作者、同一地址重新导入即更新」的既有行为。
- 不处理同一文档内 operationId 重复的情况，仍由编译阶段按文档非法处理。
- 不调整 `POST /api_mkt/tool` 的重复名称状态码（沿用 400），不改 `HttpStatusCode` 枚举。

## 3. 现状分析

- `t_mcp_tool` 只有 `(base_url, path, method)` 唯一约束，`name` 列不唯一。`ToolService._update_or_insert_tools` 里的 `except IntegrityError` 分支只会在地址唯一约束冲突时触发，而地址冲突在它之前已由 `search_tool_by_url` 查过并转成更新或 403，所以该分支对名称重复从不生效。
- `update_tools_from_spec` 的 `except IntegrityError -> 409 工具名称或地址冲突` 同理，对改名无效。
- `BaizeagentsService.add_tool` 已按 `tool_name` 查重，但文案是英文 `Tool name already registered`。
- 仓库内（含 git 历史）不存在「注册MCP工具失败」这条文案，它应来自调用方对非预期响应的兜底提示；服务端要做的就是把同名场景变成明确的错误响应。

## 4. 方案设计

### 4.1 实现

- `src/database/mapper/tool_mapper.py` 新增 `search_other_tool_by_name(db, name, exclude_id=None)`：按名称查找 `id` 不等于 `exclude_id` 的工具，用 `first()` 取第一条，历史数据已有同名行时也不会抛 `MultipleResultsFound`。
- `src/mcp_management/schemas/tool.py` 定义 `DUPLICATE_TOOL_NAME_MESSAGE = "[duplicate name] MCP工具名称已存在，请更换名称后重试"`，市场与白泽两个服务共用；`[duplicate name]` 是调用方识别错误类别的前缀，与文案之间有一个空格。
- `ToolService._require_free_name(name, tool_id=None, status_code=400)`：查到其他工具同名即抛 `HTTPException(status_code, DUPLICATE_TOOL_NAME_MESSAGE)`。
- `_update_or_insert_tools`：
  - 地址未命中（新增）时先 `_require_free_name(tool.name)`；
  - 地址命中且名称变化（改名）时先 `_require_free_name(tool.name, old_tool.id)`；名称不变的重新导入不校验，避免历史同名数据阻塞原工具的更新；
  - `except IntegrityError` 分支改为 `logger.exception` 并使用统一文案。
- `update_tools_from_spec`：`create.name != old.name` 时 `_require_free_name(create.name, old.id, status_code=409)`，状态码沿用该接口已记录的 409。
- `BaizeagentsService.add_tool`：重复 `tool_name` 时 409 + 统一文案。

### 4.2 对外契约变化

| 入口 | 场景 | 基线 | 现在 |
|---|---|---|---|
| `POST /api_mkt/tool` | 新增工具与已有工具同名 | 201，写入同名记录 | 400，`message` 为统一文案 |
| `POST /api_mkt/tool` | 地址命中原工具且改名到已有名称 | 201，写入同名记录 | 400，统一文案 |
| `PUT /api_mkt/tool/{tool_id}` | 改名为已有名称 | 201 | 409，统一文案 |
| `POST /bz_router/tool` | 重复 operationId | 409 `Tool name already registered` | 409，统一文案 |

响应仍为 `BaseResponse`：`{"code": <状态码>, "message": "[duplicate name] MCP工具名称已存在，请更换名称后重试", "data": null}`。路径、方法、请求头与响应模型不变。

### 4.3 关键决策

| 选择 | 理由 | 代价 |
|---|---|---|
| 服务层查重，不加数据库唯一约束 | 不改生产 DDL；历史同名数据不会导致启动或写入异常 | 两个请求并发提交同名工具时查重都可能通过，数据库没有唯一约束兜底；与原实现一致，需要时再加约束 |
| 同地址、同名的重新导入不校验 | 这是既有的「重新导入即更新」流程，名称没有变化 | 若历史数据中另一行与该工具同名，重新导入仍被允许，不新增也不修复重复 |
| `POST /api_mkt/tool` 用 400、`PUT` 与白泽用 409 | 沿用各入口已有的重复名称状态码，`POST` 不引入新状态码 | 同一文案在不同入口状态码不同，与基线一致 |
| 白泽入口同步改文案 | 两个创建入口对同一情况返回同一句话，调用方不必按入口区分 | 英文文案 `Tool name already registered` 不再出现 |
| 文案前加 `[duplicate name] ` 前缀 | 按用户要求，便于调用方按前缀识别错误类别 | 做精确匹配的调用方需要同步调整；集成验收脚本与文档中的文案字面量一并更新 |

## 5. 备选方案与取舍

| 方案 | 结论 |
|---|---|
| 给 `t_mcp_tool.name` 加唯一约束，靠 `IntegrityError` 返回文案 | 历史数据可能已有同名行，加约束前要先清洗；生产 DDL 需单独评审，本次不做 |
| `POST /api_mkt/tool` 同名返回 409 | 语义更准确，但该入口重复名称一直按 400 设计，且 `HttpStatusCode` 没有 409；需要时单独评审 |
| 同地址重新导入也提示重名 | 会破坏「重新导入即更新」的既有流程，拒绝 |
| 在 `HttpStatusCode` 中增加 400 / 409 | 更符合「状态码用枚举」的规范，但涉及所有现有裸数字状态码的整理，超出本次范围 |

## 6. 风险、兼容性与回退

- 以前能成功的同名导入现在返回 400；依赖「同名不同地址」写入的调用方需要先改名。上线前可用 `SELECT name, COUNT(*) FROM t_mcp_tool GROUP BY name HAVING COUNT(*) > 1` 核对历史同名数据。
- 白泽入口文案由英文改为中文，只影响展示，状态码不变。
- 回退：还原 `tool_service.py`、`baizeagents_service.py`、`tool_mapper.py` 与 `schemas/tool.py` 四个文件即可，无数据迁移。

## 7. 验证要求

- `python -m compileall -q main.py pack.py src tests` 无输出。
- `python -m unittest discover -s tests -v` 全部通过；`tests/test_tool_names.py` 覆盖新增、改名、`PUT` 改名、同地址重新导入、白泽重复注册以及 HTTP 响应体文案。
- `tests/integration/market_acceptance.py` 在连接测试库的服务上补验 `test_market_lifecycle` 与 `test_baize_registration` 的同名断言。

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-02 | 创建、改名、白泽注册拒绝同名工具并统一文案 | b0845e0 |
| 2026-12-02 | 文案前增加 `[duplicate name] ` 前缀 | 待提交 |
