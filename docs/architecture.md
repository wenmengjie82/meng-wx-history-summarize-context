# 项目架构

## 目标

将微信 4.1 本地加密数据库转换为可验证的 SQLite、结构化群聊记录和自动日报。
整个主流程不依赖微信图形界面。

## 数据流

```mermaid
flowchart TD
    A["微信加密数据库"] --> B["auto_recover_wechat4.py"]
    L["wx_key/app.log"] --> B
    B --> C["第一页 HMAC 验证"]
    C --> D["每库密钥映射 all_keys.json"]
    D --> E["解密后的数据库"]
    E --> F["export_target_chat.py"]
    F --> G["JSONL / CSV / TXT"]
    G --> H["summarize_daily_chat.py"]
    G --> I["generate_detailed_report.py"]
    H --> J["Markdown 日报"]
    I --> K["详细 PDF"]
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

## 目录职责

```text
docs/                 正式知识库
archive/research/     已证伪或阶段性研究脚本
third_party/          外部研究工具源码
解密后的数据库/       可再生敏感产物
导出的聊天记录/       可再生敏感产物
```

## 安全边界

- passphrase 只从本机日志或显式参数读取，不硬编码。
- `all_keys.json`、数据库和聊天导出由 `.gitignore` 排除。
- 日报模型调用会发送目标日期的聊天文本到配置的模型服务。
- 处理非本人数据前必须确认合法授权。
