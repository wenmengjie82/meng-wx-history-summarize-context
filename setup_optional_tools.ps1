$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Ensure-PinnedRepository {
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$Commit
    )

    if (Test-Path -LiteralPath (Join-Path $Path ".git")) {
        $current = git -C $Path rev-parse HEAD
        if ($current -eq $Commit) {
            Write-Output ('[OK] optional tool ready: {0}@{1}' -f $Path, $Commit.Substring(0, 12))
        }
        else {
            Write-Warning ('Existing optional tool preserved: {0}@{1}; recommended commit is {2}.' -f $Path, $current.Substring(0, 12), $Commit.Substring(0, 12))
        }
        return
    }

    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Path) | Out-Null
    git clone --filter=blob:none $Url $Path
    if ($LASTEXITCODE -ne 0) { throw "git clone failed: $Url" }
    git -C $Path checkout --detach $Commit
    if ($LASTEXITCODE -ne 0) { throw ('git checkout failed: {0}@{1}' -f $Path, $Commit) }
    Write-Output ('[OK] optional tool installed: {0}@{1}' -f $Path, $Commit.Substring(0, 12))
}

Ensure-PinnedRepository `
    -Path (Join-Path $PSScriptRoot "third_party\wechat-decrypt") `
    -Url "https://github.com/ylytdeng/wechat-decrypt.git" `
    -Commit "656d06a527781bc715955bdade080234a47e122b"
