#!/bin/zsh
# WeChatNotifier 首次设置：准备 Python 依赖、提取微信数据库密钥、生成默认配置。
set -uo pipefail

clear
echo "============================================================"
echo "  WeChatNotifier · 首次设置"
echo "============================================================"
echo
echo "本工具只读取本机微信数据库，不修改微信进程、不发送任何消息。"
echo

HERE="${0:A:h}"
APP=""
if   [ -d "$HERE/WeChatNotifier.app" ]; then APP="$HERE/WeChatNotifier.app"
elif [ -d "/Applications/WeChatNotifier.app" ]; then APP="/Applications/WeChatNotifier.app"
elif [ -d "$HOME/Applications/WeChatNotifier.app" ]; then APP="$HOME/Applications/WeChatNotifier.app"
fi

if [ -z "$APP" ]; then
  echo "[错误] 找不到 WeChatNotifier.app。"
  echo "请先把 app 拖进「应用程序」，并把本脚本与 app 放在同一目录后双击。"
  echo
  read -r "?按回车退出... "
  exit 1
fi

RES="$APP/Contents/Resources"
DATA="$HOME/Library/Application Support/WeChatNotifier"
mkdir -p "$DATA"
echo "应用位置：$APP"
echo "数据目录：$DATA"
echo

# ---- 1. 选择 Python ----
PY=""
PYHOME=""
if [ -x "$RES/runtime/bin/python3" ] &&
   PYTHONHOME="$RES/runtime" "$RES/runtime/bin/python3" -c 'pass' 2>/dev/null; then
  PY="$RES/runtime/bin/python3"
  PYHOME="$RES/runtime"
  echo "[1/5] Python：使用 app 内置运行时（Apple Silicon 开箱即用）"
else
  for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           "$HOME/miniconda3/bin/python3" "$HOME/miniconda3/miniconda3/bin/python3" \
           "$HOME/anaconda3/bin/python3" /usr/bin/python3; do
    if [ -x "$c" ]; then PY="$c"; break; fi
  done
  echo "[1/5] Python：使用本机 $PY"
fi

if [ -z "$PY" ]; then
  echo "[错误] 本机没有 python3，请先安装 Xcode Command Line Tools："
  echo "       xcode-select --install"
  read -r "?按回车退出... "
  exit 1
fi

runpy() {
  if [ -n "$PYHOME" ]; then PYTHONHOME="$PYHOME" "$PY" "$@"; else "$PY" "$@"; fi
}

# ---- 2. 依赖检查 / 安装（Intel Mac 走这里）----
if runpy -c 'import Crypto.Cipher.AES, zstandard' 2>/dev/null; then
  echo "[2/5] 依赖：已就绪"
else
  echo "[2/5] 正在安装依赖 pycryptodome / zstandard ..."
  runpy -m pip install --user pycryptodome zstandard 2>&1 | tail -6
  if ! runpy -c 'import Crypto.Cipher.AES, zstandard' 2>/dev/null; then
    echo "      自动安装未成功。请手动执行："
    echo "      $PY -m pip install --user pycryptodome zstandard"
  else
    echo "      依赖安装完成"
  fi
fi
echo

# ---- 3. 生成默认配置 ----
if [ ! -f "$DATA/config.json" ] && [ -f "$RES/defaults/config.json" ]; then
  cp "$RES/defaults/config.json" "$DATA/config.json"
  echo "[3/5] 已生成配置：$DATA/config.json"
else
  echo "[3/5] 配置已存在，保持不变"
fi
echo

# ---- 4. 检查微信与签名 ----
if ! pgrep -x WeChat >/dev/null 2>&1; then
  echo "[4/5] 微信未运行，尝试打开..."
  open -a WeChat 2>/dev/null || true
  sleep 3
fi
if ! pgrep -x WeChat >/dev/null 2>&1; then
  echo "[提示] 请打开并登录微信后，重新双击本脚本。"
  echo
  read -r "?按回车退出... "
  exit 0
fi

WXAPP="/Applications/WeChat.app"
if [ ! -d "$WXAPP" ]; then WXAPP="$HOME/Applications/WeChat.app"; fi
if codesign -dv --verbose=4 "$WXAPP" 2>&1 | grep -q 'flags=.*(runtime)'; then
  echo "[4/5] 微信启用了 Hardened Runtime，LLDB 无法附加读取密钥。"
  echo "      需要 ad-hoc 重签名微信（会退出微信，之后需重新扫码登录）。"
  echo "      注意：微信每次更新后都要重新做一次。"
  echo
  read -r "REPLY?现在重签名并重启微信？[y/N] "
  if [[ "$REPLY" == "y" || "$REPLY" == "Y" ]]; then
    osascript -e 'tell application "WeChat" to quit' 2>/dev/null || true
    sleep 2
    echo "      需要管理员密码："
    sudo codesign --force --deep --sign - "$WXAPP" || {
      echo "      重签名失败，请检查管理员权限后重试。"
      read -r "?按回车退出... "; exit 1
    }
    open -a WeChat
    echo
    echo "✅ 已重签名并重新打开微信。请扫码登录后，再次双击本脚本完成密钥提取。"
    echo
    read -r "?按回车退出... "
    exit 0
  else
    echo "      已跳过。仍可打开 app 查看界面，但监听需要密钥才能工作。"
    echo
    read -r "?按回车退出... "
    exit 0
  fi
else
  echo "[4/5] 微信签名检查：可附加"
fi
echo

# ---- 5. 定位数据库并提取密钥 ----
echo "[5/5] 正在定位微信数据库目录..."
DB_DIR="$(runpy - "$DATA/config.json" <<'PY'
import json, pathlib, sys
cfg_path = pathlib.Path(sys.argv[1])
try:
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
except Exception:
    cfg = {}
explicit = str(cfg.get('account_dir') or '').strip()
if explicit:
    p = pathlib.Path(explicit).expanduser() / 'db_storage'
    print(p if p.is_dir() else '')
else:
    root = pathlib.Path.home() / 'Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files'
    best, score = '', -1.0
    if root.is_dir():
        for d in root.iterdir():
            db = d / 'db_storage'
            if not db.is_dir():
                continue
            msg = db / 'message'
            files = list(msg.glob('*.db')) if msg.is_dir() else []
            m = max((f.stat().st_mtime for f in files), default=d.stat().st_mtime)
            if m > score:
                score, best = m, str(db)
    print(best)
PY
)"

if [ -z "$DB_DIR" ] || [ ! -d "$DB_DIR" ]; then
  echo "[错误] 找不到微信数据库目录。请确认微信已登录并同步过聊天记录。"
  echo "       也可手动在 $DATA/config.json 里填写 account_dir。"
  read -r "?按回车退出... "
  exit 1
fi
echo "      数据库目录：$DB_DIR"

if [ -f "$DATA/all_keys.json" ]; then
  echo "      已存在密钥文件，将覆盖重建。"
fi

echo
echo "即将提取密钥（需要管理员密码）。"
echo "首次提取时，请在工具等待期间于微信里【退出登录】再【重新登录】一次。"
echo "如果已有 passphrase 缓存则无需重登。"
echo
if [ -n "$PYHOME" ]; then
  sudo env PYTHONHOME="$PYHOME" "$PY" "$RES/scripts/wcdb_key_tool_macos.py" extract \
       --db-dir "$DB_DIR" --output "$DATA/all_keys.json" --timeout 240
else
  sudo "$PY" "$RES/scripts/wcdb_key_tool_macos.py" extract \
       --db-dir "$DB_DIR" --output "$DATA/all_keys.json" --timeout 240
fi

echo
if [ -s "$DATA/all_keys.json" ]; then
  sudo chown "$(id -u):$(id -g)" "$DATA/all_keys.json" 2>/dev/null || true
  chmod 600 "$DATA/all_keys.json"
  COUNT="$(runpy -c 'import json,sys; d=json.load(open(sys.argv[1])); print(len([k for k in d if not k.startswith("_")]))' "$DATA/all_keys.json" 2>/dev/null || echo '?')"
  echo "✅ 密钥已就绪（$COUNT 个库）→ $DATA/all_keys.json"
  echo "   权限 600，请勿外传或提交到 Git。"
else
  echo "[错误] 未生成密钥文件。若提示 LLDB 附加失败，请重新双击本脚本并选择重签名。"
fi

echo
echo "------------------------------------------------------------"
echo "下一步："
echo "  1. 打开 WeChatNotifier（点状态栏猫头 🐱，或再双击一次 app 打开窗口）"
echo "  2. 点「选择对象」，从微信好友/群列表里勾选并保存"
echo "     （保存会自动初始化游标，正在运行的监听也会自动重启）"
echo "  3. 若监听未运行，点「启动监听」即可"
echo "------------------------------------------------------------"
echo
read -r "?按回车关闭窗口... "
