# 项目架构

## 目标

将微信 4.1 本地加密数据库转换为可验证的 SQLite、结构化群聊记录和自动日报。
整个主流程不依赖微信图形界面。

## 数据流

```mermaid
flowchart TD
    X["wechat_history.config.json"] --> B
    X --> F
    X --> H
    X --> O
    X --> Q
    A["微信加密数据库"] --> B["auto_recover_wechat4.py"]
    L["wx_key/app.log"] --> B
    W["capture_wx_key.py / wx_key.dll"] --> B
    B --> C["第一页 HMAC 验证"]
    C --> D["每库密钥映射 all_keys.json"]
    D --> E["解密后的数据库"]
    E --> F["export_target_chat.py"]
    F --> G["JSONL / CSV / TXT"]
    G --> H["summarize_daily_chat.py"]
    G --> I["generate_detailed_report.py"]
    H --> J["Markdown 日报"]
    I --> K["详细 PDF"]
    G --> M["build_priority_chat_corpus.py"]
    M --> N["知识库语料"]
    N --> O["build_topic_viewpoint_index.py"]
    O --> P["话题索引 JSON / MD / PDF"]
    P --> Q["weekly_incremental_update.py"]
    Q --> P
    R["msg/attach + media_*.db"] --> S["recover_media.py"]
    S --> T["图片 / WAV / 统计清单"]
```

## 组件

### 密钥恢复与解密

`auto_recover_wechat4.py`：

1. 从显式参数或 `wx_key` 日志提取 64 位十六进制候选。
2. 读取数据库第一页 salt。
3. 派生每库密钥：
   `PBKDF2-HMAC-SHA512(passphrase, salt, 256000, 32)`。
4. 使用第一页 HMAC-SHA512 验证候选。
5. AES-256-CBC 逐页解密。
6. 使用 SQLite 查询验证输出。

数据库参数：

| 参数 | 值 |
|---|---|
| page size | 4096 |
| salt | 第一页前 16 字节 |
| reserve | 80 字节 |
| IV | reserve 前 16 字节 |
| page HMAC | SHA-512 |

### 群聊导出

`export_target_chat.py`：

- 消息表名：`Msg_` + `md5(chatroom_id)`。
- 按消息分片查找同名表并合并排序。
- `WCDB_CT_message_content = 4` 时执行 zstd 解压。
- 解析 `sender:\ncontent`、XML `fromusername`、拍一拍、引用消息。
- 使用每个消息分片的 `Name2Id` 和 `contact.db` 恢复显示名。
- 通过 `server_id` 去重，无 `server_id` 时使用分片与本地 ID。

### 日报

`summarize_daily_chat.py`：

- 输入 JSONL。
- 统计参与者、消息类型、活跃时段、文件和链接。
- 调用 DeepSeek OpenAI 兼容接口生成 Markdown。
- 接口不可用时生成本地统计摘要。

`generate_detailed_report.py`：

- 使用结构化 JSON 生成 A4 PDF。
- 模板包括 9 个固定栏目，采用 Anthropic 品牌色调（暖橙色系）。
- 配色系统：`CLAUDE_ORANGE` (#D97757) 作为主强调色，暖白背景 (#FFFCF9)，高对比度打印友好。
- ReportLab 嵌入微软雅黑字体，圆角 6mm，边框 0.5pt。
- 设计原则：克制配色（Restrained 策略）、现代简约、内容优先。
- 可复用同日期内容 JSON，避免重复模型调用。

### 重点群聊知识库

`build_priority_chat_corpus.py`：

- 根据重点群聊清单匹配群 ID 和群名。
- 过滤明显闲聊、纯表情、确认类短句和系统低信息消息。
- 保留 AI、营销、跨境、SEO/GEO、工具、问答和资源分享。
- 从应用消息、文件、网页、飞书/腾讯文档、GitHub 和原始 URL 中抽取资源索引。

`build_topic_viewpoint_index.py`：

- 将语料整理为“话题 -> 成员观点 -> 相关资源”。
- 成员观点按微信名合并，不逐条复述。
- 资源挂到对应话题下，并输出 Markdown、JSON 和 PDF。
- 对模型 JSON 截断和网络失败采用有限重试；资源密集块会继续细分，避免无限递归。

`batch_build_priority_indexes.py` 与 `summarize_priority_progress.py`：

- 批量处理 20 个重点群聊。
- 生成批处理结果和总进度。
- 当前基准为 `done=20, pending=0`，全部话题索引错误块为 0。

### 每周增量更新

`weekly_incremental_update.py`：

1. 可先调用 `auto_recover_wechat4.py` 刷新解密数据库。
2. 读取 `导出的聊天记录/重点群聊/增量更新状态.json`。
3. 对每个重点群只查询 `create_time` 大于上次处理时间、且不晚于运行日前一天 23:59:59 的新消息。
4. 只把新增有效内容合并到已有的同名知识库语料、话题索引和 PDF。
5. 无新增时不改动既有群聊内容，也不重复总结旧消息。
6. 真实运行后追加 `增量更新日志.md` 和 `增量更新日志.jsonl`，只记录统计与异常，不记录聊天正文。

Codex App 已安排任务 `微信聊天知识库每周增量更新` 每周一 09:15 运行，
并调用 `run_weekly_incremental_update.ps1` 作为本地执行入口。

### 统一配置与健康检查

`project_config.py`：

- 统一加载 `wechat_history.config.json`，相对路径均以项目根目录解析。
- 账号、数据库目录、默认群、重点群、输出路径和模型参数集中管理。
- 配置只记录密钥环境变量名，不记录真实 API key、图片 key 或 passphrase。
- 命令行参数继续覆盖配置默认值，保持原有入口兼容。

`health_check.py`：

- 检查配置、数据库、增量状态、20 个索引、错误块、PDF 完整性和脱敏仓库。
- 输出只保留计数、时间和状态，不输出群名、群 ID、聊天正文或敏感路径。

### 媒体恢复与缺失密钥捕获

`recover_media.py`：

- 复用第三方 `decode_all_dats` 批量恢复 V1/V2/XOR 图片。
- 遍历 `media_*.db` 多分片，将 SILK 语音恢复为 WAV。
- 支持 dry-run、幂等跳过、单项失败隔离和原子写入。

`capture_wx_key.py`：

- 复用 `wx_key.dll`，自动发现微信进程并轮询候选。
- 候选必须先通过数据库第一页 HMAC，再进入每库密钥派生和解密。
- 完整 passphrase 只存在于当前 Python 进程内存，不打印、不写普通日志。

## 目录职责

```text
docs/                 正式知识库
archive/research/     已证伪或阶段性研究脚本
third_party/          外部研究工具源码
解密后的数据库/       可再生敏感产物
导出的聊天记录/       可再生敏感产物
导出的朋友圈/         可再生敏感产物
```

## 安全边界

- passphrase 只从本机日志或显式参数读取，不硬编码。
- `all_keys.json`、数据库和聊天导出由 `.gitignore` 排除。
- 发布到 GitHub 的上下文仓库必须使用脱敏副本，不包含真实 wxid、群 ID、聊天正文、导出产物、key 或日志。
- 日报模型调用会发送目标日期的聊天文本到配置的模型服务。
- 处理非本人数据前必须确认合法授权。
