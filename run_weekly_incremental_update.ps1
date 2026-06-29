$ErrorActionPreference = "Stop"

Set-Location -LiteralPath $PSScriptRoot

$env:WECHAT_TOPIC_REQUEST_TIMEOUT = "120"
$env:WECHAT_TOPIC_NETWORK_RETRIES = "2"

$python = (Get-Command python -ErrorAction Stop).Source
$logPath = Join-Path $PSScriptRoot "weekly_incremental_update.log"
& $python ".\weekly_incremental_update.py" *> $logPath
