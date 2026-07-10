# 用户指南

## 首次运行

```powershell
cd "D:\Agent-Project\claude-project\test_wechat_history_summarize"
python -m pip install -r requirements.txt
Copy-Item .\wechat_history.config.example.json .\wechat_history.config.json
notepad .\wechat_history.config.json
python health_check.py
cmd.exe /d /c 全自动恢复并导出.bat
```

先在统一配置中填写本机账号目录、默认群和重点群。API key、图片 key、passphrase 不写入配置。不需要打开聊天窗口、滚动记录或复制粘贴。

## 运行结果

流程完成后查看：

```text
导出的聊天记录/
导出的聊天记录/每日总结/
```

推荐文件：

- `*.jsonl`：保留全部字段，适合程序处理。
- `*.csv`：适合 Excel。
- `*.txt`：适合直接阅读。
- `*_总结.md`：简明日报。
- `群聊日报_*_详细版.pdf`：模板化详细日报。

## 指定日期

```powershell
python summarize_daily_chat.py --date 2026-06-14
python generate_detailed_report.py --date 2026-06-14 --refresh
```

`--refresh` 会重新调用模型生成详细版内容；不传时优先复用已有内容 JSON。

## 导出其他群

先获取群 ID，然后运行：

```powershell
python export_target_chat.py --chat "123456789@chatroom"
```

导出器会自动计算消息表 MD5，并从联系人库读取群名。

## 不使用模型

Markdown 日报可强制使用本地统计：

```powershell
python summarize_daily_chat.py --date 2026-06-14 --no-ai
```

详细 PDF 依赖模型生成结构化内容，或依赖已有的详细版内容 JSON。

## 重点群聊知识库语料

知识库语料不要按消息逐条罗列。默认使用“话题索引”结构：

1. 先提取具体讨论话题。
2. 每个话题下列出给出回答、建议或判断的微信成员名。
3. 合并同一成员在同一话题下的多次发言，输出该成员观点摘要。
4. 文章、文件、飞书/腾讯文档、GitHub 等资源必须挂到对应话题下。
5. 纯寒暄、表情、确认、无上下文短句等闲聊不进入知识库正文。

样例生成命令：

```powershell
python build_topic_viewpoint_index.py
```

输出：

```text
导出的聊天记录/重点群聊/*_话题索引样例.md
导出的聊天记录/重点群聊/*_话题索引样例.json
导出的聊天记录/重点群聊/*_话题索引样例.pdf
```

如果已经有话题索引 JSON，只想重新生成 Markdown/PDF：

```powershell
python build_topic_viewpoint_index.py --from-index-json "导出的聊天记录/重点群聊/【AI】孟健-OpenClaw实践者社区_话题索引样例.json"
```

## 每周自动增量更新

已创建 Codex App 已安排任务：

```text
微信聊天知识库每周增量更新
```

运行时间：每周一 09:15。

它会在当前项目工作区执行：

```powershell
run_weekly_incremental_update.ps1
```

自动流程：

1. 刷新解密后的微信数据库。
2. 读取 `增量更新状态.json` 里每个重点群最后处理到的时间。
3. 只查询该时间之后、运行日前一天 23:59:59 之前的新消息。例如 7 月 6 日运行时，只更新到 7 月 5 日结束。
4. 过滤闲聊后，只把新增内容合并到已有的同名知识库语料、话题索引和 PDF。
5. 没有新增消息时，不重复总结既有聊天内容。

手动检查是否还有增量：

```powershell
python weekly_incremental_update.py --dry-run --skip-recover --no-ai
```

手动执行一次真实增量更新：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\run_weekly_incremental_update.ps1"
```

查看任务：打开 Codex 左侧「已安排」页面，搜索 `微信聊天知识库每周增量更新`。

日志位置：

```text
weekly_incremental_update.log
```

这份日志是最近一次运行的原始命令日志，会被下一次执行覆盖。

每次更新的累积复盘日志：

```text
导出的聊天记录/重点群聊/增量更新日志.md
导出的聊天记录/重点群聊/增量更新日志.jsonl
```

累积日志只记录执行时间、数据截止时间、检查群数、新增消息数、有效消息数、资源数、错误数和更新群聊清单，不记录聊天正文、密钥或个人敏感记录。

状态文件：

```text
导出的聊天记录/重点群聊/增量更新状态.json
```

## 隐私提示

- JSONL 包含原始聊天内容。
- 模型摘要会把目标日期的聊天文本发送到已配置的模型接口。
- 不要将导出目录、`all_keys.json` 或 `wx_key` 日志共享给无关人员。

故障处理见 [operator-runbook.md](operator-runbook.md)。
