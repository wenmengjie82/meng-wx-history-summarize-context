# 媒体批量恢复与 wx_key 捕获

首次使用前安装固定版本的可选工具：

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_optional_tools.ps1
```

脚本从上游仓库安装固定提交的 `wechat-decrypt`，已有本地版本时只核对提交，不覆盖本地修改。验证过的 `wx_key.dll` 已与 MIT 许可证和 SHA-256 一起封存在 `vendor/wx-key-runtime/`，避免上游历史改写后无法恢复。

## 1、媒体候选预演

先只统计，不写媒体文件：

```powershell
python recover_media.py --kind all --dry-run
```

输出只包含候选数量、格式分布和数据库错误，不包含聊天正文、群名或媒体内容。

## 2、批量恢复图片

老 XOR 和 V1 图片可直接恢复。微信 4.x V2 图片需要图片 AES key；配置文件只保存环境变量名，真实值从当前进程环境或 `a-login` 注入。

```powershell
python recover_media.py --kind images
```

如果环境中没有图片 key，可在已登录微信且刚打开过 2-3 张大图时临时从进程扫描：

```powershell
python recover_media.py --kind images --try-image-key
```

进程扫描得到的图片 key 只在本次进程内使用，不打印、不写入配置或普通日志。

输出到 `导出的媒体/图片/`，保持聊天哈希与月份目录结构。恢复过程具备：

- 已存在文件自动跳过。
- 单文件失败隔离。
- 临时文件原子替换。
- 不打印图片 key。

## 3、批量恢复语音

语音默认恢复为 WAV，需要可选依赖：

```powershell
python -m pip install silk-python
python recover_media.py --kind voices
```

输出目录使用聊天标识的 SHA-256 短哈希，不在控制台打印联系人或群名。支持 `media_*.db` 多分片、重复项跳过和单条失败隔离。

## 4、缺失历史 wx_key 时捕获

前提：Windows x64、标准微信 PC 4.x、用户本人有权访问的数据。默认使用项目内 `vendor/wx-key-runtime/wx_key.dll`。

```powershell
python capture_wx_key.py
```

流程：

1. 自动寻找 `Weixin.exe` 进程。
2. 注入并安装临时 hook。
3. 轮询 32 字节候选。
4. 候选必须通过当前数据库第一页 HMAC。
5. 验证后直接在内存中派生每库密钥并执行恢复。
6. 无论成功、失败或超时，都调用 `CleanupHook` 清理远程资源。

只验证捕获、不派生：

```powershell
python capture_wx_key.py --capture-only
```

只派生每库密钥、不解密：

```powershell
python capture_wx_key.py --derive-only
```

若无法初始化，依次检查：微信是否已经登录、Python 与微信是否都是 x64、是否需要管理员权限、当前微信版本是否超出 DLL 特征码支持范围。工具不会打印完整候选，只输出 HMAC 验证结果和 SHA-256 短指纹。
