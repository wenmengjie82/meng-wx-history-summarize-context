$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
python .\health_check.py @args
exit $LASTEXITCODE
