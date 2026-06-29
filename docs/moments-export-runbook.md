# 微信朋友圈导出运行说明

## 用途

`export_my_moments.py` 用于从已解密的 `sns/sns.db` 中导出当前账号自己的朋友圈。它复用 `third_party/wechat-decrypt/export_sns.py` 中已经验证过的 XML、zstd、hex、base64 和老朋友圈脏 XML 解析逻辑。

## 默认入口

```powershell
python export_my_moments.py
```

默认读取：

```text
解密后的数据库\sns\sns.db
```

默认输出：

```text
导出的朋友圈\我的朋友圈\
```

输出文件：

- `moments.jsonl`：完整结构化记录，一行一条。
- `moments.csv`：便于表格查看的摘要。
- `timeline.html`：本地可打开的朋友圈时间线。
- `export_summary.json`：数量、类型和媒体匹配统计。
- `media\*`：从本地缓存匹配并解码出的图片，能匹配到才会生成。

## 隐私边界

- `导出的朋友圈/` 已加入 `.gitignore`，不要提交导出的正文、互动和媒体。
- 控制台只打印数量、类型和输出路径，不打印朋友圈正文。
- 处理其他账号或设备时，先重新确认 `sns.db` 来自本人有权访问的数据目录，并使用 `--user-name` 指定对应 wxid。

## 常用参数

只导出正文和互动，不扫描本地媒体缓存：

```powershell
python export_my_moments.py --no-media-cache
```

尝试从在线微信进程中临时提取图片 AES key，并用它解本地朋友圈图片缓存：

```powershell
python export_my_moments.py --try-image-key
```

这个参数不会打印密钥，也不会把密钥写入 `config.json`。如果微信进程里没有可验证的图片 key，导出仍会正常完成，只是 `local_media_items` 可能为 0。

指定账号：

```powershell
python export_my_moments.py --user-name wxid_xxxxx
```

指定输出目录：

```powershell
python export_my_moments.py --output-dir 导出的朋友圈\我的朋友圈_20260629
```
