# 项目代理说明

## 当前事实

- 项目路径：`<PROJECT_DIR>`
- 微信版本：标准微信 PC 版 `4.1.10.31`
- 数据目录：`C:\Users\<YOUR_USER>\Documents\xwechat_files\<WXID_DIR>\db_storage`
- 默认群 ID：`<CHATROOM_ID>@chatroom`
- `2026-06-15` 已验证：21/21 数据库解密、36,410 条消息导出、zstd 错误 0。
- `2026-06-29` 已验证：20/20 重点群聊话题索引完成、错误块 0、PDF 完整。
- `2026-07-11` 已验证：统一配置接入、第一方测试 10/10、健康检查 `overall=ok`、媒体 dry-run 图片 80,471/语音 5,890。
- GitHub 脱敏上下文仓库：`https://github.com/wenmengjie82/meng-wx-history-summarize-context`。

## 主流程

```text
wx_key 日志
  -> auto_recover_wechat4.py
  -> 解密后的数据库/
  -> export_target_chat.py
  -> 导出的聊天记录/*.jsonl|csv|txt
  -> summarize_daily_chat.py
  -> generate_detailed_report.py
重点群清单/导出
  -> build_priority_chat_corpus.py
  -> build_topic_viewpoint_index.py
  -> batch_build_priority_indexes.py
  -> summarize_priority_progress.py
  -> 每周增量：weekly_incremental_update.py
```

一键入口：

```powershell
cmd.exe /d /c 全自动恢复并导出.bat
```

## 加密事实

- 微信 4.1 缓存的是 32 字节 passphrase，不是可直接用于所有数据库的统一密钥。
- 每库密钥：
  `PBKDF2-HMAC-SHA512(passphrase, db_salt, 256000, 32)`。
- 页面参数：page size 4096、reserve 80、HMAC-SHA512。
- 必须先用第一页 HMAC 验证密钥，再执行解密。

## 活跃代码

- `auto_recover_wechat4.py`：passphrase 搜索、每库密钥派生、页面解密。
- `export_target_chat.py`：群表定位、zstd/XML 解析、发言人映射、三格式导出。
- `summarize_daily_chat.py`：Markdown 日报，接口失败时本地回退。
- `generate_detailed_report.py`：Anthropic 品牌色调的现代简约 PDF（暖橙色系）。
- `export_my_moments.py`：从 `sns/sns.db` 导出当前账号自己的朋友圈，输出到 `导出的朋友圈/`。
- `build_priority_chat_corpus.py`：重点群聊清单匹配、闲聊过滤、资源索引、知识库语料生成。
- `build_topic_viewpoint_index.py`：话题索引、成员观点、资源挂接和 PDF 渲染。
- `batch_build_priority_indexes.py`：重点群聊批处理入口，支持按群筛选和刷新索引。
- `summarize_priority_progress.py`：汇总 20 个重点群聊处理进度。
- `weekly_incremental_update.py`：按 `create_time` 只读取新增消息，默认截止到运行日前一天 23:59:59，覆盖更新既有产物，并追加每次更新复盘日志。
- `project_config.py`：统一加载账号、数据库目录、群聊、模型、媒体和运行路径配置。
- `health_check.py`：检查数据库、20/20 索引、错误块、PDF、增量时效和脱敏 Git 备份。
- `recover_media.py`：批量恢复图片与多分片语音，支持 dry-run、幂等跳过和失败隔离。
- `capture_wx_key.py`：历史日志缺失时复用 `wx_key.dll` 捕获候选，先经数据库 HMAC 验证再恢复。
- `run_weekly_incremental_update.ps1`：Codex 已安排任务调用的本地执行入口。
- `requirements.txt`：运行依赖。
- `PRODUCT.md`：产品上下文和用户定义。
- `DESIGN.md`：配色系统、排版规范和组件标准。

历史失败实验位于 `archive/research/`，仅用于复盘，不得作为当前入口。

## 红线

1. 不输出或提交完整 passphrase、数据库密钥、`all_keys.json`、聊天正文。
   `导出的朋友圈/` 同样视为敏感导出目录，不提交正文、互动和媒体。
2. 不重新执行已证伪的 key_info 片段暴力组合。
3. 不把项目重新描述为“必须手工复制”。
4. 不把标准微信误写为第三方 xwechat 修改版。
5. 处理其他账号或设备时，必须重新验证 passphrase 与数据库第一页 HMAC。
6. 所有处理仅限用户本人有权访问的数据。

## 自动化依赖

- 自动解密依赖本机仍保留可通过当前数据库 HMAC 验证的 `wx_key` 历史 passphrase。
- AI 摘要会调用已配置的外部模型接口；Markdown 摘要接口失败时自动使用本地统计回退。
- 详细 PDF 在模型接口不可用时只能复用已有的同日期详细版内容 JSON。
- 话题索引使用 `WECHAT_TOPIC_REQUEST_TIMEOUT` 和 `WECHAT_TOPIC_NETWORK_RETRIES` 控制网络超时与有限重试。
- 每周增量任务由 Codex App 已安排任务 `微信聊天知识库每周增量更新` 调度，默认每周一 09:15 运行，状态文件为 `导出的聊天记录/重点群聊/增量更新状态.json`，累积日志为 `增量更新日志.md` 和 `增量更新日志.jsonl`。

## 思路转换原则

连续失败时先重新检查假设层级：

1. 当前候选是 passphrase 还是最终 enc_key？
2. 密钥是否需要按数据库 salt 派生？
3. 是否存在历史 hook 日志，而不是只能依赖当前进程？
4. 能否用 HMAC 做确定性验证，避免盲试打开数据库？

详细依据见 `docs/retrospective.md`。

## 验证

```powershell
python -m py_compile auto_recover_wechat4.py export_target_chat.py summarize_daily_chat.py generate_detailed_report.py
python -m py_compile build_priority_chat_corpus.py build_topic_viewpoint_index.py batch_build_priority_indexes.py weekly_incremental_update.py
python -m unittest discover -s tests -v
python health_check.py
python recover_media.py --kind all --dry-run
cmd.exe /d /c 全自动恢复并导出.bat
```

验收信号：

- `derived and verified 21/21 database keys`
- `decrypted=21, failed=0`
- `messages=36410, decode_errors=0`
- 日报与详细 PDF 文件存在且可提取文本。
- `summarize_priority_progress.py` 输出 `done=20, pending=0`。
- 全部 `*_话题索引.json` 的 `errors` 数为 0，PDF 文件以 `%%EOF` 结束。
- `weekly_incremental_update.py --dry-run --skip-recover --no-ai` 在无新增时输出 `new_messages=0`，并显示 `data_until` 为运行日前一天 23:59:59。
- 第一方合成数据库测试全部通过，健康检查输出 `overall=ok`。

