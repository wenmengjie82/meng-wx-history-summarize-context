# 微信聊天记录全自动恢复、导出与日报

本项目面向微信 PC 版 `4.1.10.31`，可在不操作微信图形界面的情况下完成：

1. 恢复微信 4.1 数据库 passphrase。
2. 派生并验证每个数据库的独立密钥。
3. 解密数据库并验证 SQLite 可读性。
4. 导出指定群聊为 JSONL、CSV 和 TXT。
5. 生成 Markdown 日报和模板化详细 PDF。
6. 将重点群聊整理为“话题 -> 成员观点 -> 相关资源”的知识库语料和 PDF。
7. 每周按增量更新重点群聊索引，避免重复抓取和重复总结。

## 已验证状态

`2026-06-15` 端到端回归结果：

- 加密数据库：`21/21` 解密成功。
- 目标群：`<CHATROOM_ID>@chatroom`，群名 `2026 磊哥出海圈`。
- 导出消息：`36,410` 条。
- 消息范围：`2025-08-28 21:39:41` 至 `2026-06-15 00:56:33`。
- zstd 解码错误：`0`。
- `2026-06-14` 日报：`144` 条消息，`27` 位参与者。
- 详细 PDF：`4` 页紧凑版，包含摘要、技巧、热点、资源、金句、QA、排行榜和热度分布。

`2026-06-29` 重点群聊知识库结果：

- 重点群聊：`20/20` 已完成。
- 话题索引错误块：`0`。
- PDF：`20/20` 可正常结束并打开。
- 增量更新：默认只更新到运行日前一天 23:59:59，并追加每次更新复盘日志。
- Codex 已安排任务：`微信聊天知识库每周增量更新`，每周一 `09:15` 运行。

`2026-07-11` 工程化回归结果：

- 统一配置接管账号、目录、群聊、模型和媒体参数。
- 合成 SQLite 测试覆盖增量边界、损坏分片、无新增幂等和日志格式。
- `health_check.py` 一次检查数据库、20/20 索引、错误块、PDF、增量时效和 GitHub 备份。
- `recover_media.py` 真实 dry-run 识别 V2 图片 `80,471`、语音 `5,890`，数据库错误 `0`。
- `capture_wx_key.py` 支持历史日志缺失时通过 DLL hook 捕获，并先做数据库 HMAC 验证。

完整成功过程、失败路线和思路转换见
[docs/retrospective.md](docs/retrospective.md)。
增量任务故障复盘见 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

## 安装

```powershell
cd "<PROJECT_DIR>"
python -m pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File .\setup_optional_tools.ps1
```

复制统一配置模板并填写本机账号、群聊和目录：

```powershell
Copy-Item .\wechat_history.config.example.json .\wechat_history.config.json
```

真实配置不会进入 Git，API key 和数据库 passphrase 不得写入配置文件。
可选工具脚本会从上游仓库安装固定提交版本的图片解码器；验证过的 `wx_key.dll` 与 MIT 许可证以最小运行时形式封存在 `vendor/wx-key-runtime/`。

依赖：

- Python 3.13
- PyCryptodome
- zstandard
- ReportLab

## 一键运行

```powershell
cmd.exe /d /c 全自动恢复并导出.bat
```

批处理依次执行：

1. `auto_recover_wechat4.py`
2. `export_target_chat.py`
3. `summarize_daily_chat.py`
4. `generate_detailed_report.py`

日报脚本未传 `--date` 时，使用运行时北京时间日期减 1 天。

## 单独运行

```powershell
# 恢复密钥并解密全部数据库
python auto_recover_wechat4.py

# 导出默认目标群
python export_target_chat.py

# 生成指定日期 Markdown 日报
python summarize_daily_chat.py --date 2026-06-14

# 生成指定日期详细 PDF
python generate_detailed_report.py --date 2026-06-14 --refresh

# 检查整个项目健康状态
python health_check.py

# 预演媒体批量恢复
python recover_media.py --kind all --dry-run

# 历史 wx_key 缺失时捕获并立即验证/恢复
python capture_wx_key.py
```

导出其他群：

```powershell
python export_target_chat.py --chat "<chatroom-id>@chatroom"
```

## 输出

```text
解密后的数据库/
导出的聊天记录/
├── 2026 磊哥出海圈.jsonl
├── 2026 磊哥出海圈.csv
├── 2026 磊哥出海圈.txt
├── 2026 磊哥出海圈_导出信息.json
└── 每日总结/
    ├── 2026-06-14_2026 磊哥出海圈_总结.md
    ├── 2026-06-14_2026 磊哥出海圈_元数据.json
    ├── 2026-06-14_2026 磊哥出海圈_详细版内容.json
    ├── 2026-06-14_2026 磊哥出海圈_详细版元数据.json
    └── 群聊日报_2026 磊哥出海圈_2026-06-14_详细版.pdf
```

JSONL 保留完整原始内容；CSV/TXT 使用清洗后的可读内容。

## 模型配置

摘要脚本支持 DeepSeek OpenAI 兼容接口：

| 环境变量 | 用途 |
|---|---|
| `DEEPSEEK_API_KEY` | 首选 API 密钥 |
| `DEEPSEEK_BASE_URL` | 可选接口地址 |
| `ANTHROPIC_AUTH_TOKEN` | 兼容现有环境的备用密钥 |
| `ANTHROPIC_BASE_URL` | 兼容现有环境的备用地址 |
| `WECHAT_SUMMARY_MODEL` | 默认 `deepseek-chat` |
| `WECHAT_TOPIC_REQUEST_TIMEOUT` | 话题索引 API 请求超时，默认 `120` 秒 |
| `WECHAT_TOPIC_NETWORK_RETRIES` | 话题索引网络错误重试次数，默认 `2` |

Markdown 摘要接口失败时会生成本地统计报告。详细 PDF 需要可用的模型接口，
除非已有同日期的详细版内容 JSON。

## 文档

- [用户指南](docs/user-guide.md)
- [项目架构](docs/architecture.md)
- [技术分析](docs/technical-analysis.md)
- [运维手册](docs/operator-runbook.md)
- [项目复盘](docs/retrospective.md)
- [交接状态](docs/handoff.md)
- [统一配置与健康检查](docs/configuration-and-health.md)
- [媒体批量恢复与 wx_key 捕获](docs/media-and-key-capture.md)
- [变更日志](CHANGELOG.md)

## GitHub 发布副本

已推送脱敏上下文仓库：

```text
https://github.com/wenmengjie82/meng-wx-history-summarize-context
```

发布副本只包含源码、文档和必要许可说明；不包含 `all_keys.json`、解密数据库、聊天导出、朋友圈导出、日志、PDF、JSONL、CSV、真实 wxid、真实群 ID 或本机用户名路径。

## 安全

- `all_keys.json`、`wx_key` 日志、解密数据库和聊天导出均为敏感数据。
- 不得输出、提交或分享完整 passphrase 或数据库密钥。
- 项目仅用于恢复和分析用户本人有权访问的数据。

