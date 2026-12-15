# 启动 SQL 目录

在本目录直接添加 UTF-8 文件，按文件名排序，例如 `20261215_001_add_index.sql`。
每次启动都会执行所有脚本。使用可重复执行的 PostgreSQL SQL，先确认已有对象定义符合预期。
禁止自行控制事务、使用 psql 元命令或 CREATE INDEX CONCURRENTLY。空库初始化另见根目录 README。

000_init_db.sql 始终排在增量之前。可在目标空库单独执行，或由服务启动时自动执行。
修改模型时同步更新该文件并新增日期命名的增量脚本。已有同名对象不会因 IF NOT EXISTS 被修正。
