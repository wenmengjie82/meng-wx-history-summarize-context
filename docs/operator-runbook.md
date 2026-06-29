# 运维手册

## 环境检查

```powershell
python --version
python -m pip install -r requirements.txt
python -m py_compile auto_recover_wechat4.py export_target_chat.py summarize_daily_chat.py generate_detailed_report.py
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

## 验证产物

```powershell
python -c "import json,pathlib; p=pathlib.Path('导出的聊天记录/2026 磊哥出海圈.jsonl'); print(sum(1 for _ in p.open(encoding='utf-8')))"
```

当前基准值为 `36410`。

## 安全操作

- 不打印完整 passphrase 或 enc_key。
- 不提交 `all_keys.json`、解密数据库和导出内容。
- 处理日志时仅展示密钥前缀。
- 清理机器前先确认是否仍需保留可复用的 `wx_key` 日志。
