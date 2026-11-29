#!/usr/bin/env python3
"""微信 4.x 数据库密钥提取入口（Windows）。

两种用法：
  1. 自动提取：python extract_keys.py
     调用同目录的 wcdb_key_tool_windows.py（只读扫描微信进程的运行时对象/
     passphrase），把验证通过的 all_keys.json 写到 %APPDATA%\\WeChatNotifier。
  2. 手动导入：python extract_keys.py --import D:\\path\\to\\all_keys.json
     当你用别的工具已拿到密钥文件时，直接校验并复制过来。

只有能通过数据库第 1 页 HMAC-SHA512 校验的密钥才是可用的；本脚本会做基本
格式校验，真正的正确性由监听器首次查询时再校验一次。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
HUNTER = TOOLS_DIR / "wcdb_key_tool_windows.py"

DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "WeChatNotifier"
TARGET = DATA_DIR / "all_keys.json"


def data_dir() -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR


def validate_keys_file(path: Path) -> int:
    """返回可用密钥数量（下划线开头的 _meta/_db_dir 不算）。"""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"密钥文件不是合法 JSON：{exc}")
    if not isinstance(raw, dict):
        raise SystemExit("密钥文件根节点必须是 JSON 对象")
    n = 0
    for rel, value in raw.items():
        if str(rel).startswith("_"):
            continue
        key = value.get("enc_key") if isinstance(value, dict) else value
        if isinstance(key, str) and len(key) == 64:
            try:
                bytes.fromhex(key)
                n += 1
            except ValueError:
                pass
    if n == 0:
        raise SystemExit("密钥文件里没有找到任何 64 位 hex 的 enc_key")
    return n


def install(src: Path) -> int:
    n = validate_keys_file(src)
    data_dir()
    shutil.copy2(src, TARGET)
    print(f"[OK] 已安装 {n} 个库密钥到：{TARGET}")
    return n


def auto_extract(extra: list[str] | None = None) -> None:
    if not HUNTER.is_file():
        raise SystemExit(f"缺少密钥提取脚本：{HUNTER}")
    print("=" * 64)
    print("微信 4.x 数据库密钥自动提取（只读扫描，不修改微信进程）")
    print("=" * 64)
    print("[提示] 请确保微信已登录；若首次使用 4.1+，脚本会自动尝试")
    print("       Config.Cipher 运行时扫描，再回退到旧版内存扫描。")
    print("[提示] 读取进程内存建议以管理员身份运行本脚本。")
    print()

    tmp = data_dir() / "all_keys.extracted.json"
    cmd = [sys.executable, "-u", str(HUNTER), "extract", "--output", str(tmp)]
    if extra:
        cmd.extend(extra)
    result = subprocess.run(cmd, cwd=str(TOOLS_DIR))
    if result.returncode != 0:
        raise SystemExit("\n[失败] 自动提取未成功，请用 --import 手动导入密钥文件。")

    if not tmp.is_file():
        raise SystemExit("\n[失败] 未生成密钥文件，请用 --import 手动导入。")
    n = install(tmp)
    print(f"\n完成。共 {n} 个库密钥。现在可以打开托盘 App 点「选择对象」了。")


def main() -> None:
    parser = argparse.ArgumentParser(description="微信 4.x 数据库密钥提取/导入")
    parser.add_argument("--import", dest="import_file", help="手动导入已有的 all_keys.json")
    parser.add_argument("--db-dir", help="微信 db_storage 目录（自动检测失败时手动指定）")
    args = parser.parse_args()

    if args.import_file:
        src = Path(args.import_file).expanduser()
        if not src.is_file():
            raise SystemExit(f"文件不存在：{src}")
        install(src)
        return

    extra: list[str] = []
    if args.db_dir:
        extra = ["--db-dir", args.db_dir]
    auto_extract(extra)


if __name__ == "__main__":
    main()
