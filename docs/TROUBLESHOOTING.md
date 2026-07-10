# 故障复盘记录

## 增量 dry-run 因单个 message 数据库损坏中断

- 症状：执行 `weekly_incremental_update.py --dry-run --skip-recover --no-ai` 时，SQLite 报 `database disk image is malformed`。
- 原因：增量脚本在定位群聊消息表时逐个打开 `解密后的数据库/message/message_*.db`，其中某个库损坏或不完整会导致整个任务中断。
- 修复：增量脚本使用容错版数据库扫描；单个库读取失败时跳过该库，记录 `db_errors`，继续处理其它库和群聊。
- 验证：dry-run 已完成，输出 `data_until=2026-07-05 23:59:59`，并在受影响群记录 `db_errors=1`。
- 预防：每周自动任务的正式更新日志会记录数据库跳过/读取错误；若 `db_errors` 持续增加，先重新执行解密恢复，再复查消息库完整性。

## 合成测试结束时 SQLite 文件无法删除

- 症状：Windows `TemporaryDirectory` 清理时报 `WinError 32`，提示 `message_*.db` 正被另一进程使用。
- 原因：`sqlite3.Connection` 的上下文管理器只管理事务，不会在退出 `with` 时自动关闭连接。
- 修复：增量分片发现和消息读取统一使用 `contextlib.closing(sqlite3.connect(...))`。
- 验证：增量边界、损坏分片和无新增幂等测试均可立即清理临时目录。
- 预防：所有临时或可替换 SQLite 文件必须显式关闭连接，不把 `with sqlite3.connect()` 误当作文件句柄语义。

## 健康检查联网核对 GitHub 超时

- 症状：`health_check.py --check-remote` 在网络或 Git 凭据代理异常时等待较久。
- 原因：`git ls-remote` 依赖外部网络，而本地健康检查不应被网络可用性绑死。
- 修复：默认只比较本地 HEAD 与 `origin/main` 缓存；仅在人工核验时显式传 `--check-remote`。
- 验证：默认健康检查无需联网即可完成并返回备份状态。
- 预防：定时任务使用默认模式，远端实时核对放在人工发布或巡检流程中。

## 可选工具脚本误报安装成功

- 症状：上游仓库已强制改写历史，`git checkout <旧提交>` 报错，但 PowerShell 脚本仍继续打印安装成功。
- 原因：Windows PowerShell 的 `$ErrorActionPreference = "Stop"` 不会自动把原生 `git.exe` 的非零退出码变成异常。
- 修复：每次 `git clone` 和 `git checkout` 后显式检查 `$LASTEXITCODE`；不可再获取的 `wx_key.dll` 改为连同许可证和 SHA-256 最小化封存。
- 验证：媒体解码依赖可从固定公开提交安装；hook DLL 的五个导出函数和文件哈希均可核对。
- 预防：所有 PowerShell 原生 CLI 调用都必须检查 `$LASTEXITCODE`，不能只依赖 `$ErrorActionPreference`。
