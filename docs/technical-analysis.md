# 技术分析

## 环境

- 操作系统：Windows 11
- 微信 PC 版：`4.1.10.31`
- Python：3.13
- 数据目录：
  `C:\Users\<YOUR_USER>\Documents\xwechat_files\<WXID_DIR>\db_storage`

## 加密结论

微信 4.1 数据库不是“一个原始 key 解全部库”的模型。

`wx_key` 捕获的是 32 字节 passphrase。每个数据库使用自己的前 16 字节
salt，派生独立 enc_key：

```text
enc_key = PBKDF2-HMAC-SHA512(
    passphrase,
    db_page_1[0:16],
    iterations=256000,
    dklen=32
)
```

派生密钥通过第一页 HMAC 验证后才可信。验证比尝试打开 SQLite 更快，也能明确
区分“候选错误”和“解密实现错误”。

## 页面结构

| 项目 | 值 |
|---|---|
| 页面大小 | 4096 |
| salt | 第一页前 16 字节 |
| AES | AES-256-CBC |
| reserve | 80 字节 |
| HMAC | SHA-512 |
| HMAC page number | 小端 32 位 |

第一页解密后需要恢复 `SQLite format 3\0` 文件头。其他页面解密主体后补齐
reserve 区域。

## 消息结构

目标群 ID：

```text
<CHATROOM_ID>@chatroom
```

消息表：

```text
Msg_9bb9a3fb8923ff074f4fca446f507cd8
```

该表存在于：

- `message_1.db`：25,645 条，较早历史。
- `message_0.db`：10,765 条，较新历史。

合计 36,410 条。

关键字段：

- `real_sender_id`：映射到当前分片 `Name2Id.rowid`。
- `message_content`：文本或压缩二进制。
- `WCDB_CT_message_content = 4`：zstd。
- `local_type`：消息类型。
- `server_id`：优先去重键。

群消息发送人可能出现在三处：

1. `sender:\ncontent` 前缀。
2. XML `fromusername` 节点或属性。
3. `real_sender_id -> Name2Id`。

## 已证伪方法

| 方法 | 结果 | 证据 |
|---|---|---|
| 从 `key_info_data` 滑窗提取 32 字节直接 key | 失败 | 所有候选均未通过第一页 HMAC |
| 75 组标准 SQLCipher 参数组合 | 失败 | 无一产生有效 SQLite |
| 手工 AES-CBC 猜参数 | 失败 | 文件头与页面校验均不成立 |
| PyWxDump 3.1.46 | 失败 | 未识别微信 4.1 进程 |
| 仅扫描当前进程内存 | 未捕获 | 当前运行阶段未再次经过 Cipher 初始化 |

这些失败不表示数据库不可解密，只说明最初把 passphrase、enc_key 和运行阶段混为一谈。

## 成功验证

`2026-06-15`：

- 日志候选：1 个通过数据库 HMAC。
- 每库密钥：21/21 派生并验证。
- SQLite：21/21 解密后可查询。
- 目标群：36,410 条。
- zstd 解码错误：0。
- 发言人未知/系统项由 1,031 降至 358，其中 355 条为真实系统通知。

完整过程见 [retrospective.md](retrospective.md)。
