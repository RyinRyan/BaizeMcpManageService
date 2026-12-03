# 同构多实例工号迁移

FastAPI 生命周期在每个实例启动 APScheduler，退出时等待任务完成。触发时间由 account_migration.cron 决定，为标准 5 段 crontab 表达式（分 时 日 月 周），经 `CronTrigger.from_crontab` 编译并按上海时区（`TZ_SHANGHAI`）解释，默认 `0 2 * * *` 即每日 02:00；配置加载时校验字段数与取值，非法值抛 `ValueError`，进程不启动。不支持 6 段（含秒）表达式与 `@daily` 等宏。url 与 cron 同属 Nacos 文档的 account_migration 段，不取自本地 config.yaml。同库同键调用 pg_try_advisory_lock。失败者立即归还连接；成功者复用同一 PostgreSQL 会话读五列、分批写五表，每批最多查询 1000 个工号。网络请求期间保留连接但无活动事务。锁释放或取得结果不确定时丢弃连接，避免锁随连接返回池中。

数据库会话终止后释放锁。单批失败回滚；先前提交的批次保留，下次扫描可继续。该策略保证执行互斥；迟到触发可能重新扫描，中断后没有当轮自动接管。关闭共享的换号 URL 并重启服务可停用。历史数据需从备份恢复。

`start_scheduler` 在启动日志中报告任务状态：未配置 `account_migration.url` 时记录 WARNING，注册成功后记录 INFO，内容为任务 ID、cron 表达式、时区与按 UTC+8 格式化的下次执行时间。换号接口地址属于内部地址，不写入日志。
