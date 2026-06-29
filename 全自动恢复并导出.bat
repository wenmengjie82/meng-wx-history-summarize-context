@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"

echo [1/4] Recovering and decrypting WeChat databases...
python auto_recover_wechat4.py
if errorlevel 1 goto :failed

echo [2/4] Exporting target chat...
python export_target_chat.py
if errorlevel 1 goto :failed

echo [3/4] Generating the daily Markdown summary...
python summarize_daily_chat.py
if errorlevel 1 goto :failed

echo [4/4] Generating the detailed PDF report...
python generate_detailed_report.py
if errorlevel 1 goto :failed

echo.
echo Completed. Output directory:
echo %CD%\导出的聊天记录
exit /b 0

:failed
echo.
echo Automation failed with exit code %errorlevel%.
exit /b %errorlevel%
