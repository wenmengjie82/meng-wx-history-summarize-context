# 故障复盘记录

## 增量 dry-run 因单个 message 数据库损坏中断

- 症状：执行 `weekly_incremental_update.py --dry-run --skip-recover --no-ai` 时，SQLite 报 `database disk image is malformed`。
- 原因：增量脚本在定位群聊消息表时逐个打开 `解密后的数据库/message/message_*.db`，其中某个库损坏或不完整会导致整个任务中断。
- 修复：增量脚本使用容错版数据库扫描；单个库读取失败时跳过该库，记录 `db_errors`，继续处理其它库和群聊。
- 验证：dry-run 已完成，输出 `data_until=2026-07-05 23:59:59`，并在受影响群记录 `db_errors=1`。
- 预防：每周自动任务的正式更新日志会记录数据库跳过/读取错误；若 `db_errors` 持续增加，先重新执行解密恢复，再复查消息库完整性。


