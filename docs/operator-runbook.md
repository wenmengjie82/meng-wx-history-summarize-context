# 运维手册

## 环境检查

先确认本机统一配置存在且健康：

```powershell
python health_check.py
```

配置模板为 `wechat_history.config.example.json`，真实文件为 `wechat_history.config.json`，后者不得提交。

```powershell
python --version
python -m pip install -r requirements.txt
python -m py_compile auto_recover_wechat4.py export_target_chat.py summarize_daily_chat.py generate_detailed_report.py
python -m py_compile build_priority_chat_corpus.py build_topic_viewpoint_index.py batch_build_priority_indexes.py weekly_incremental_update.py
```

## 完整冒烟测试

```powershell
cmd.exe /d /c 全自动恢复并导出.bat
```

成功信号：

```text
derived and verified 21/21 database keys
decrypted=21, failed=0
messages=36410, decode_errors=0
mode=ai
PDF: ...详细版.pdf
```

## 环境变量

| 名称 | 必需 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 二选一 | DeepSeek/OpenAI 兼容密钥 |
| `DEEPSEEK_BASE_URL` | 否 | 默认 `https://api.deepseek.com` |
| `ANTHROPIC_AUTH_TOKEN` | 二选一 | 兼容既有环境 |
| `ANTHROPIC_BASE_URL` | 否 | 末尾 `/anthropic` 会被自动移除 |
| `WECHAT_SUMMARY_MODEL` | 否 | 默认 `deepseek-chat` |
| `WECHAT_TOPIC_REQUEST_TIMEOUT` | 否 | 话题索引 API 请求超时，默认 `120` 秒 |
| `WECHAT_TOPIC_NETWORK_RETRIES` | 否 | 话题索引网络错误有限重试次数，默认 `2` |

## 常见故障

### 找不到 passphrase

错误：

```text
no passphrase candidates found
```

检查：

1. `C:\Users\<YOUR_USER>\AppData\Roaming\wx_key\app.log` 是否存在。
2. 日志是否属于同一账号、设备和数据库批次。
3. 可用 `--passphrase-hex` 显式提供，但不得写入源码或文档。

如果缓存已失效，需要重新在微信登录/Cipher 初始化阶段捕获 passphrase。

### 候选无法验证

错误：

```text
no cached wx_key passphrase verified
```

说明候选与数据库不匹配。不要继续随机尝试 SQLCipher 参数；先检查账号、数据库目录和
日志来源。

### 找不到消息表

错误：

```text
message table not found
```

检查：

- 群 ID 是否完整包含 `@chatroom`。
- 解密后的 `message_*.db` 是否存在。
- 表名是否为 `Msg_` + 群 ID 的 MD5。

### PDF 缺少 ReportLab

```powershell
python -m pip install -r requirements.txt
```

### 模型接口失败

- Markdown 日报会自动回退本地统计。
- 详细 PDF 可复用已有内容 JSON；重新生成时需要有效接口。
- 检查 base URL、token 和 `WECHAT_SUMMARY_MODEL`。

### 话题索引 JSON 失败或超时

- 先设置 `WECHAT_TOPIC_REQUEST_TIMEOUT=120` 和 `WECHAT_TOPIC_NETWORK_RETRIES=2`。
- 不要重复整群盲跑；优先确认 `build_topic_viewpoint_index.py` 是否会拆分失败块。
- 资源密集群如果短块仍失败，应继续缩小块或改用资源流索引，不要无限递归重试。

### 每周增量更新

查看计划任务：打开 Codex 左侧「已安排」页面，搜索 `微信聊天知识库每周增量更新`。

手动 dry-run：

```powershell
python weekly_incremental_update.py --dry-run --skip-recover --no-ai
```

真实执行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\run_weekly_incremental_update.ps1"
```

验证点：

- 无新增时输出 `new_messages=0`。
- 默认数据截止到运行日前一天 23:59:59；例如 7 月 6 日运行时，输出应包含 `data_until=2026-07-05 23:59:59`。
- `导出的聊天记录/重点群聊/增量更新状态.json` 覆盖 20 个群。
- `导出的聊天记录/重点群聊/增量更新日志.md` 和 `导出的聊天记录/重点群聊/增量更新日志.jsonl` 会在真实运行时追加本次统计。
- 累积更新日志不得包含聊天正文、密钥、完整数据库路径或个人敏感记录。
- 不新增周报或重复索引文件，只覆盖同名既有产物。

### 媒体批量恢复

先预演真实缓存数量：

```powershell
python recover_media.py --kind all --dry-run
```

图片正式恢复需要 `WECHAT_IMAGE_AES_KEY` 已由 `a-login` 或当前进程环境提供；语音正式恢复需要可选依赖 `silk-python`。

### 历史 wx_key 日志缺失

```powershell
python capture_wx_key.py
```

该入口会连接现有标准微信进程，捕获候选后先做当前数据库 HMAC 验证，再直接恢复。若只想验证捕获链路，使用 `--capture-only`。不应把捕获值复制到命令行、文档或 Git。

## 验证产物

```powershell
python -c "import json,pathlib; p=pathlib.Path('导出的聊天记录/2026 磊哥出海圈.jsonl'); print(sum(1 for _ in p.open(encoding='utf-8')))"
```

当前基准值为 `36410`。

重点群聊进度：

```powershell
python summarize_priority_progress.py
```

当前验收信号：

```text
done=20, pending=0
```

## 安全操作

- 不打印完整 passphrase 或 enc_key。
- 不提交 `all_keys.json`、解密数据库和导出内容。
- 处理日志时仅展示密钥前缀。
- 清理机器前先确认是否仍需保留可复用的 `wx_key` 日志。

