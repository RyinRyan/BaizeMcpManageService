# ADS 审计验证

Python 3.12，安装 requirements.txt 后执行。初次环境 SOCKS 缺少 socksio，取消测试进程代理后四个错误消失。真实路由最初 422 漏记，修复 include_router 前缀处理后通过。python -m unittest discover -s tests 共 106 项，104 通过、1 跳过、1 失败。工号显示探针返回原工号，7e408e3 同样失败，原因待查。

|模块|验证|
|---|---|
|配置、日志、管理 API|全量发现，另加 -p 'test_*log*.py' 28 项 OK|
|市场 MCP、白泽 MCP、OpenAPI 编译、Dify 流|全量发现中的本地用例|
|数据库|缺少测试库，部署后补验|
|打包|未变更，发布流水线补验|
|文档|git diff --check 通过|

|集成用例|结果|
|---|---|
|test_market_lifecycle|未执行，无运行实例|
|test_invalid_requests|未执行，无运行实例|
|test_baize_registration|未执行，无运行实例|
|test_database_roundtrip.py|跳过，skipped=1|

上线前在 ADS 核对采集路径、代理源 IP 和字段解析。

## 业务上下文回归

同上命令及集成环境限制。专项首次单独运行缺少数据库配置，模拟配置后 30 项通过。test_sync_service_isolation 通过 12 个并发请求调用同步白泽 Service，test_failed_commit 模拟提交失败，均验证单条记录和对象归属。全量 108 项，106 通过、1 跳过、1 项原工号探针失败。
