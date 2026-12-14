# 提交前架构检查

基于 40d7ec1。将原有代码规范与依赖方向测试集中到 tests/architecture。
Git 钩子导出暂存区至临时目录，隔离原仓库 Git 环境后执行检查；已有工作树及暂存区保持不变。
静态用例仅依赖 Python 标准库。完整检查复用 build_scripts/verify.sh，不访问生产数据库或修改其他服务。
本地钩子不能强制覆盖未安装钩子的其他克隆。新克隆须执行 README 中的初始化步骤。
回退时恢复原仓库 hooksPath 配置并还原此变更。

## 检查范围

- tests/architecture/test_code_style.py 对生产代码的函数内 import、例外名单和全仓库业务与测试模块说明进行检查。
- tests/architecture/test_boundaries.py 以 AST 检查公开函数及方法的返回标注、重复属性赋值、G.CTL.03 三个条件上限及 G.FMT.02 行长 120 上限。
- 解析绝对和相对 import，禁止数据库依赖业务入口和 FastAPI/FastMCP，禁止管理层依赖运行时，禁止工具定义模块依赖管理层或运行时。运行时仅在 app.py 组装管理应用。检测 src 内静态导入环。
- 限制 httpx/httpx2 客户端构造入口，检查 src 模块顶层赋值和表达式直接触发的配置读取、数据库引擎与调度器初始化。
- Ruff 检查生产和测试代码；格式验证覆盖生产代码及架构用例。Pyright 检查 src、main.py 和 pack.py。
- 静态规则不解析动态导入和间接调用，不替代 CodeCheck 平台和业务回归。

## 运行

工作区运行 sh build_scripts/architecture.sh。暂存区运行 sh .githooks/pre-commit。
Git 普通提交和自动合并提交使用同一入口。入口先校验架构用例文件存在，再运行完整检查。
全量 unittest discovery 也发现架构用例，以便不使用 Git 钩子的测试入口得到相同覆盖。
