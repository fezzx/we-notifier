@echo off
chcp 65001 >nul
title WeChatNotifier Windows 一键打包
cd /d "%~dp0"
setlocal

echo ============================================================
echo   WeChatNotifier Windows 一键打包
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 没有找到 python。请先安装 Python 3.10+ 并勾选 "Add Python to PATH"。
    echo 下载地址：https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/4] 创建/复用虚拟环境 .venv
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto fail
)

echo [2/4] 安装依赖（PyQt5 / pycryptodome / zstandard / pyinstaller）
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt -q
if errorlevel 1 goto fail

echo [3/4] 校验透明帧资源（与 macOS 共用的 shared 目录）
if not exist "..\shared\assets\cat_alpha\f000.png" (
    echo [错误] 缺少 ..\shared\assets\cat_alpha 透明帧目录。
    echo 请确认仓库根目录下有 shared\assets\cat_alpha 的 240 张 f*.png。
    goto fail
)

echo [4/4] 运行 PyInstaller 打包
if exist "build" rmdir /s /q build
if exist "dist" rmdir /s /q dist
".venv\Scripts\python.exe" -m PyInstaller build.spec --noconfirm --clean
if errorlevel 1 goto fail

echo.
echo ============================================================
echo   打包完成！
echo ============================================================
echo 成品目录：dist\WeChatNotifier\
echo 主程序：  dist\WeChatNotifier\WeChatNotifier.exe
echo.
echo 分发时把整个 dist\WeChatNotifier 文件夹压缩即可，
echo 并附上 使用说明.txt。首次使用需以管理员身份运行
echo WeChatNotifier.exe 旁的「首次设置.bat」提取密钥。
echo.
pause
exit /b 0

:fail
echo.
echo [失败] 打包过程中出错，请阅读上方日志。
pause
exit /b 1
