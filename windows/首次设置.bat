@echo off
chcp 65001 >nul
title 微信消息通知 - 首次设置
cd /d "%~dp0"

echo ============================================================
echo   微信消息通知 - 提取数据库密钥
echo ============================================================
echo.
echo 本脚本只读取你自己微信进程的运行时数据，不修改微信、不联网。
echo 请确保：
echo   1. 微信已经登录；
echo   2. 建议以管理员身份运行本脚本（读取进程内存需要权限）。
echo.
echo 微信 4.1+ 会自动扫描 Config.Cipher 运行时对象；
echo 老版本 4.0.x 走内存扫描。只有能通过数据库 HMAC 校验的
echo 密钥才会被保存。
echo.
echo ------------------------------------------------------------
pause

if exist "WeChatNotifier.exe" (
    "WeChatNotifier.exe" --setup
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo [错误] 找不到 WeChatNotifier.exe，也没有 python。
        echo 请从解压后的完整目录运行本脚本。
    ) else (
        python -u "wcdb_key_tool_windows.py" extract --output "%APPDATA%\WeChatNotifier\all_keys.json"
    )
)

echo.
echo ------------------------------------------------------------
if exist "%APPDATA%\WeChatNotifier\all_keys.json" (
    echo [完成] 密钥已就绪：%APPDATA%\WeChatNotifier\all_keys.json
    echo 现在可以打开 WeChatNotifier，点「选择对象」了。
) else (
    echo [未完成] 没有生成密钥文件。请确认微信已登录，并以管理员身份重试。
    echo 若自动提取失败，可用其他工具导出 all_keys.json 后，
    echo 运行：WeChatNotifier.exe --setup-import 你的密钥文件路径
)
echo.
pause
