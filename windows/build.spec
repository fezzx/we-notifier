# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：WeChatNotifier Windows 版。

单目录模式（onedir）便于把密钥提取器、透明帧、默认配置等资源放在exe同级，
避免 onefile 每次解压 44MB 帧序列导致启动缓慢。
"""
from pathlib import Path

# 构建时的工作目录是 windows/；SPECPATH 指向 windows/build.spec
ROOT = Path(SPECPATH).parent.parent  # noqa: F821 — 仓库根
WIN = ROOT / "windows"
SHARED = ROOT / "shared"
SRC = WIN / "src"
ASSETS = SHARED / "assets"           # 与 macOS 共用猫图标和透明帧
TOOLS = WIN / "tools"
DEFAULTS = WIN / "defaults"

datas = [
    (str(SRC / "wx_notify.py"), "."),                    # 监听脚本（--listener 模式加载）
    (str(TOOLS / "wcdb_key_tool_windows.py"), "."),      # 密钥提取器（--setup 模式加载）
    (str(ASSETS / "status_cat.png"), "."),               # 托盘白猫图标
    (str(WIN / "首次设置.bat"), "."),                     # App 内「数据库密钥」行调用
    (str(DEFAULTS / "config.json"), "defaults"),         # 默认配置
    (str(ASSETS / "cat_alpha"), "cat_alpha"),            # 240 张透明帧
]

a = Analysis(  # noqa: F821
    [str(SRC / "app.py")],
    pathex=[str(SRC), str(TOOLS)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "Crypto", "Crypto.Cipher", "Crypto.Cipher.AES",
        "zstandard", "winreg", "runpy",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "scipy"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WeChatNotifier",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # GUI 程序，无控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS / "status_cat.png"),
)
coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="WeChatNotifier",
)
