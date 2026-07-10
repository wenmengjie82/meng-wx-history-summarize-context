# 交接状态

## 当前可用

- 一键完成密钥恢复、数据库解密、群聊导出、Markdown 日报和详细 PDF。
- 默认账号、数据目录和目标群已写入脚本默认值。
- 研究失败过程已收敛到 `docs/retrospective.md`。
- 旧实验脚本位于 `archive/research/`。
- 设计系统文档：`PRODUCT.md` 定义产品上下文，`DESIGN.md` 定义配色和组件规范。
- 重点群聊已支持知识库语料整理：`build_priority_chat_corpus.py` 生成重点群清单和基础语料，`build_topic_viewpoint_index.py` 生成“话题 -> 成员观点 -> 相关资源”的话题索引。
- 20 个重点群聊的话题索引、知识库语料和 PDF 已完成；`summarize_priority_progress.py` 可刷新总进度。
- 每周增量更新已接入：`weekly_incremental_update.py` 只读取上次处理后、运行日前一天 23:59:59 前的新增消息，覆盖更新既有群聊产物；`run_weekly_incremental_update.ps1` 是 Codex 已安排任务调用的本地执行入口。
- Codex 已安排任务：`微信聊天知识库每周增量更新`，每周一 09:15 运行。项目根目录 `weekly_incremental_update.log` 保留最近一次原始日志；`导出的聊天记录/重点群聊/增量更新日志.md` 和 `增量更新日志.jsonl` 追加每次复盘统计。
- 统一配置已接入：`wechat_history.config.json` 管理账号、目录、群聊、模型和媒体入口，真实配置不进 Git。
- 第一方合成数据库测试已覆盖增量边界、损坏分片、无新增幂等和日志格式。
- `health_check.py` 可一次输出数据库、20/20 索引、错误块、PDF、增量时效和备份状态。
- `recover_media.py` 已支持图片与多分片语音批量恢复；`capture_wx_key.py` 已支持历史日志缺失时的内存捕获与 HMAC 验证。
- 脱敏上下文仓库已推送：`https://github.com/wenmengjie82/meng-wx-history-summarize-context`，提交 `5f3b8ef90c418bc561664c87a01990d9bb41cc56`。

## 当前基准

| 项目 | 基准 |
|---|---|
| 微信版本 | 4.1.10.31 |
| 数据库 | 21 |
| 解密成功 | 21 |
| 目标群消息 | 36,410 |
| 解码错误 | 0 |
| `2026-06-14` 消息 | 144 |
| `2026-06-14` 参与者 | 27 |
| 详细 PDF | 4 页紧凑版 |
| 重点群聊 | 20/20 |
| 话题索引错误块 | 0 |
| 定时增量任务 | 每周一 09:15 |

## 接手顺序

1. 阅读 `README.md`。
2. 阅读 `AGENTS.md` 红线。
3. 阅读 `docs/retrospective.md`，避免重复失败路线。
4. 运行 `python -m pip install -r requirements.txt`。
5. 运行 `cmd.exe /d /c 全自动恢复并导出.bat`。
6. 对照 `docs/operator-runbook.md` 验证输出。
7. 若要整理重点群知识库，优先运行 `python build_topic_viewpoint_index.py` 生成话题索引，不要回退为逐条消息摘录。
8. 若要发布到 GitHub，只从脱敏发布副本推送，不要从含导出产物的工作目录直接推。

## 后续优先级

1. 把已恢复媒体与消息 `local_id`/资源索引做双向引用。
2. 为导出器增加自动发现群聊及按名称选择。
3. 为 hook 捕获增加隔离机上的真实微信版本矩阵回归。
4. 为语音恢复补充可选依赖安装检测和批量转录队列。
5. 将健康检查接入每周任务结束通知。
