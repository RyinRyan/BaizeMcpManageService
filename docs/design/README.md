# 需求与设计文档

归档本服务的需求与设计：为什么做、做到什么程度、怎么做、放弃了什么、风险在哪。归档规范见根目录 [AGENTS.md](../../AGENTS.md)「文档归档」。

## 索引

| 文档 | 主题 | 状态 | 基线提交 | 关联验证记录 |
| [server-schema.md](server-schema.md) | 服务端点与存量表 | 已实现 | be0b2d9 | [验证](../verify/server-schema.md) |
|---|---|---|---|---|
| [ads-audit.md](ads-audit.md) | ADS 管理接口审计 | 已实现 | 7e408e3 | [验证](../verify/ads-audit.md) |
| [operation-log.md](operation-log.md) | 操作日志 operation.log：管理接口写请求的操作人、操作与结果 | 已实现 | cf571bd | [验证记录](../verify/operation-log.md) |
| [log-file-storage.md](log-file-storage.md) | 运行日志落文件：日志目录可配置、按天或大小滚动、仅交互终端输出 stderr | 已实现 | 99a084e | [验证记录](../verify/log-file-storage.md) |
| [context-path.md](context-path.md) | 服务上下文根与网关路由 | 已实现 | 06d48ef | [验证记录](../verify/context-path.md) |
| [service-architecture.md](service-architecture.md) | 单进程 FastMCP 4 服务重构的总体需求与架构 | 已实现 | bc7de94 | [../verify/README.md](../verify/README.md) 的常驻验证手段 |
| [contract-comparison.md](contract-comparison.md) | 与 br_xingyun_Rel 分支的接口 / 数据库契约比对 | 已完成比对 | bc7de94 | 同上 |
| [logging-loguru.md](logging-loguru.md) | 日志切换到 loguru，统一格式并加 UTC+8 时间戳 | 已实现，待提交 | 基于 bc7de94 | [../verify/logging-loguru.md](../verify/logging-loguru.md) |
| [mcp-loopback-proxy.md](mcp-loopback-proxy.md) | MCP 客户端与回环上游的代理处理：集成验收 initialize 失败的根因、请求作用域 Provider、回环上游不走代理 | 已实现，待企业环境补验 | 81b12de | [../verify/mcp-loopback-proxy.md](../verify/mcp-loopback-proxy.md) |
| [pack-script.md](pack-script.md) | 源码打包脚本 pack.py：只归档 git 跟踪的文件，行尾与打包机无关 | 已实现 | e97634a | [../verify/pack-script.md](../verify/pack-script.md) |
| [database-pool.md](database-pool.md) | 数据库连接池容量与超时可配置：压测 QueuePool 超时的根因与默认值调整 | 已实现，待提交 | d1f531d | [../verify/database-pool.md](../verify/database-pool.md) |
| [duplicate-tool-name.md](duplicate-tool-name.md) | 同名 MCP 工具的创建校验与统一错误信息 | 已实现，待提交 | 59befe9 | [../verify/duplicate-tool-name.md](../verify/duplicate-tool-name.md) |
| [config-sources.md](config-sources.md) | 配置来源固定拆分：config.yaml 只放引导配置，环境值只来自 Nacos | 已实现，待部署环境补验 | 6f668ab | [../verify/config-sources.md](../verify/config-sources.md) |

## 什么时候写

- 接口契约、数据格式、运行时行为、基础设施（配置、日志、部署）发生变化的改动，动手实现前先写设计文档。
- 修 bug、补测试、改文案不要求单独成文，但若改变了既有设计决策，要更新对应文档并记录变更。

## 命名

`<topic>.md`，kebab-case，一个主题一个文件；同一主题的验证记录放在 `docs/verify/<topic>.md`，文件名相同。

## 模板

复制以下骨架新建文档：

```markdown
# 需求设计：<主题>

| 项 | 内容 |
|---|---|
| 状态 | 草稿 / 评审中 / 已实现 / 已废弃 |
| 日期 | YYYY-MM-DD（Asia/Shanghai） |
| 基线提交 | <hash> |
| 关联验证记录 | docs/verify/<topic>.md |

## 1. 背景与需求
问题来源、现状痛点、需求方与验收口径。

## 2. 目标与非目标

## 3. 现状分析
相关代码路径、现有行为、约束。

## 4. 方案设计
总体方案；关键决策逐条写「选择 / 理由 / 代价」；对接口、数据、配置、部署的影响。

## 5. 备选方案与取舍

## 6. 风险、兼容性与回退

## 7. 验证要求
本次改动必须通过的验证项，对应 AGENTS.md「验证规范」。

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
```
