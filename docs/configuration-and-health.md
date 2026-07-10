# 统一配置与健康检查

## 1、配置文件

项目统一读取根目录 `wechat_history.config.json`。该文件包含本机账号目录、数据库目录、默认群聊、20 个重点群名称、输出目录和模型参数，但不得写入 API key、图片 AES key 或数据库 passphrase。

首次迁移或换机时：

```powershell
Copy-Item .\wechat_history.config.example.json .\wechat_history.config.json
notepad .\wechat_history.config.json
```

真实配置已被 `.gitignore` 排除。可提交和分享的只有 `wechat_history.config.example.json`。

配置优先级：

1. 命令行显式参数。
2. API key、图片 key 等环境变量。
3. `wechat_history.config.json`。
4. 代码中的安全默认值。

如果需要临时使用另一份配置：

```powershell
$env:WECHAT_HISTORY_CONFIG = "D:\安全位置\wechat_history.config.json"
python health_check.py
```

## 2、密钥边界

- `model.api_key_env` 只保存环境变量名，不保存真实 API key。
- `media.image_aes_key_env` 只保存图片 key 的环境变量名。
- API key 等长期密钥从 `D:\Agent-Project\a-login` 加载。
- 数据库 passphrase 由历史日志读取或 hook 临时捕获；hook 捕获值只在内存中做 HMAC 验证。

## 3、健康检查

推荐入口：

```powershell
powershell -ExecutionPolicy Bypass -File .\run_health_check.ps1
```

或：

```powershell
python health_check.py
```

一次检查以下项目：

- 统一配置是否存在、字段是否合法。
- 加密和解密数据库数量。
- 重点群清单、增量状态、话题索引是否均为 20 个。
- 话题索引 JSON 能否解析、错误块是否为 0。
- 20 份 PDF 是否以 `%%EOF` 正常结束。
- 最近增量截止时间、数据陈旧天数和错误数。
- 脱敏 Git 仓库是否干净、是否与本地 `origin/main` 一致。

默认把脱敏结果写入 `运行状态/健康检查_latest.json`。需要联网核对 GitHub 实际 HEAD 时使用：

```powershell
python health_check.py --check-remote
```

自动任务不建议默认使用 `--check-remote`，避免网络或 Git 凭据代理阻塞本地健康检查。
