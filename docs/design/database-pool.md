# 需求设计：数据库连接池容量与超时可配置

| 项 | 内容 |
|---|---|
| 状态 | 已实现 |
| 日期 | 2026-12-02（Asia/Shanghai） |
| 基线提交 | d1f531d |
| 关联验证记录 | docs/verify/database-pool.md |

## 1. 背景与需求

一轮压测中大部分请求返回 500，服务日志为 `QueuePool limit of size 5 overflow 10 reached, connection timed out, timeout 30.00`，出现在 `GET /api_mkt/servers`（分页）与 `GET /api_mkt/tool/{tool_id}` 两个同步接口上。

需求：定位根因，并让连接池容量与等待时间能按部署环境配置，避免短时过载演变成 30 秒级挂起和大面积 500。

## 2. 目标与非目标

目标：

- 连接池的 `pool_size`、`max_overflow`、`pool_timeout` 可以在 Nacos 的 `database` 段配置，带类型与范围校验。
- 默认值与本服务的线程模型匹配：同步接口最多 40 个并发（anyio 默认线程上限），默认连接池上限与之对齐；等待超时从 30 秒降到 5 秒，过载时快速失败，而不是长时间占住工作线程。

非目标：

- 不修改接口状态码契约。连接池超时仍走现有 `SQLAlchemyError` 处理链返回 500，改为 503 需单独评审。
- 不改表结构与索引。`t_mcp_tool_reference` 缺少 `server_id`、`tool_id` 索引是独立的性能问题，生产 DDL 需单独评审。
- 不引入异步 SQLAlchemy，不调整 anyio 线程上限。

## 3. 现状分析

### 3.1 代码路径

- `src/database/conn.py` 中 `create_engine(database_url(), pool_pre_ping=True)` 没有传连接池参数，使用 SQLAlchemy 默认值。在本机用项目虚拟环境核对（SQLAlchemy 2.0.58）：`QueuePool size=5 max_overflow=10 timeout=30.0`，与报错一致。
- 管理 API 的路由是同步函数，由 FastAPI 放入 anyio 线程池执行，默认上限 40（anyio 4.16.0 实测）。`Session` 通过 `Depends(get_db)` 注入，请求结束时由 FastAPI 的 ExitStack 关闭并归还连接。
- MCP 运行时通过 `asyncio.to_thread` 在默认执行器里调用 `get_db_context()`（`repository.py`、`record_usage`），与同步接口共用同一个连接池。

### 3.2 已排除的原因

- 不是连接泄漏：`SessionLocal` 只在 `conn.py` 中使用；`get_db` 是生成器依赖，由 FastAPI 负责 `close`；`get_db_context()` 的两处调用都在 `with` 内；MCP 路径里 `record_usage` 在 `call_next` 之前就完成并关闭会话，没有跨上游 HTTP 调用持有会话。
- 不是会话收尾被饿死：FastAPI 0.165.0 的 `contextmanager_in_threadpool` 用独立的 `CapacityLimiter(1)` 执行依赖的 `__exit__`，源码注释说明这正是为了避开「上下文管理器自带连接池」时的相互等待。归还连接不依赖那 40 个工作线程里的空位。

### 3.3 根因与放大因素

1. 容量不足。连接池上限 15（5 + 10），而同步接口最多可有 40 个请求同时执行。第 16 个及之后的请求在 `pool.connect()` 上阻塞，每个请求都占着一个 anyio 工作线程。
2. 30 秒等待过长。到达率超过连接池的服务能力时，排队请求要等满 30 秒才失败；期间压测工具继续加压，排队的请求越积越多，形成正反馈。这解释了为什么是大部分请求失败，而不是少量失败。
3. overflow 连接抖动。SQLAlchemy 对超出 `pool_size` 的 overflow 连接在归还时直接关闭（本机实测：`pool_size=2, max_overflow=2` 时，每轮 4 个并发请求都会新建 2 个连接）。持续过载时每个请求周期都要经历 TCP 握手、PostgreSQL 认证与会话初始化，数据库侧 CPU 和每个请求的持有时长同时上升，有效吞吐进一步下降。
4. 每个请求的网络往返。`pool_pre_ping` 一次、查询一次、读请求归还前的 `ROLLBACK` 一次；分页接口另有一次 `COUNT`。持有时长约为 3 到 4 个网络往返加查询时间，连接数不变时，往返延迟越高吞吐越低。

## 4. 方案设计

### 4.1 配置项

在 Nacos 的 `database` 段（关闭 Nacos 时为本地 `config.yaml`）增加三个可选项，缺省时取默认值：

| 配置项 | 默认值 | 校验 | 说明 |
|---|---|---|---|
| `database.pool_size` | 20 | 整数，1 到 1000 | 常驻连接数。按稳态并发设置，避免依赖 overflow。 |
| `database.max_overflow` | 20 | 整数，0 到 1000 | 峰值时允许额外新建的连接数，归还时关闭。 |
| `database.pool_timeout` | 5 | 数字，大于 0 且不超过 300 | 等待空闲连接的秒数，超时抛 `sqlalchemy.exc.TimeoutError`。 |

默认上限 40 与 anyio 同步接口线程上限一致：只有同步接口的流量不会在连接池上排队，叠加 MCP 流量时才会出现短暂等待。

### 4.2 实现要点

- `src/config/settings.py`：`_database()` 解析并校验三个字段，`database.url` 与 `host/port/...` 两种配置方式都适用，`null` 视为缺省。新增 `pool_options()` 返回传给 `create_engine` 的关键字参数。
- `database.url` 中不允许再写同名查询参数（如 `?pool_size=50`），否则启动时报 `ValueError`。原因是 SQLAlchemy 对「URL 与关键字参数同时出现」只会抛出难以定位的 `TypeError`，在配置加载阶段直接拒绝更清楚。
- `src/database/conn.py`：`create_engine(database_url(), pool_pre_ping=True, **pool_options())`。
- 非法值抛 `ValueError`，信息带完整字段名，与现有的 `database.port must be an integer between 1 and 65536` 风格一致。

### 4.3 关键决策

| 选择 | 理由 | 代价 |
|---|---|---|
| 默认 20 / 20 / 5，而不是沿用 SQLAlchemy 的 5 / 10 / 30 | 上限 40 与同步接口线程上限对齐；20 个常驻连接覆盖常见压测并发并减少 overflow 抖动；5 秒让过载快速暴露 | 单实例最多占用数据库 40 个连接，需确认 `max_connections` 余量（见第 6 节） |
| 配置放在 `database` 段，不写进 URL | 与现有 `database.*` 字段一致，启动时即可校验类型与范围 | 需要拒绝 URL 中重复出现的连接池参数 |
| 保留 `pool_pre_ping=True` | 防火墙断连或数据库重启后的失效连接能在取出时被替换 | 每次取出多一次 `SELECT 1` |

### 4.4 对配置与部署的影响

- 现有 Nacos 配置不改也能启动，三个新字段全部可选。
- 修改后需重启服务，与现有配置加载方式一致。
- 部署时核对：`（pool_size + max_overflow）× 实例数` 应小于 PostgreSQL 的 `max_connections`，并为其他客户端留出余量。

## 5. 备选方案与取舍

| 方案 | 结论 |
|---|---|
| 把连接池参数写进 `database.url` 查询串 | 可用，但对运维不直观，也无法在配置加载阶段校验；与本方案冲突时直接报错 |
| 把 anyio 线程上限降到连接池容量 | 多余请求会在线程池入口排队而不占线程，但该上限是进程级全局值，FastMCP 的同步操作也共用，影响面不可控，暂不采用 |
| 连接池超时返回 503 | 语义更准确，也便于网关重试，但状态码属于对外契约，需单独评审并同步契约文档与测试 |
| 为 `t_mcp_tool_reference(server_id)`、`(tool_id)` 建索引 | 分页接口的关联计数与 MCP 绑定查询都在做顺序扫描，建索引能缩短连接持有时长；涉及生产 DDL，单独评审 |
| 切换异步 SQLAlchemy | 改动面覆盖全部 mapper 与服务，与本次目标不成比例 |

## 6. 风险、兼容性与回退

- 数据库连接数：默认上限从 15 提高到 40。数据库 `max_connections` 较小或多实例部署时，在 Nacos 中调低 `pool_size` 或 `max_overflow`。
- 快速失败：等待超过 `pool_timeout` 的请求以 500 返回，不再继续等待；调用方应把它当作过载信号。
- 回退：在 Nacos 中设置 `pool_size: 5`、`max_overflow: 10`、`pool_timeout: 30` 即恢复原来的行为；代码回退只需还原 `conn.py` 与 `settings.py`。

## 7. 验证要求

- `python -m compileall -q main.py pack.py src tests` 无输出。
- `python -m unittest discover -s tests -v` 全部通过；`tests/test_config.py` 覆盖默认值、显式配置、非法值、URL 冲突与引擎装配。
- 压测复测：同样压力下不再出现 `QueuePool limit` 日志；若仍出现，按第 6 节继续调整容量，或排查数据库侧耗时。

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-02 | 连接池容量与超时改为可配置，并调整默认值 | 待提交 |
