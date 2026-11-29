#!/bin/zsh
set -euo pipefail

DIR="${0:A:h}"
APP="/Applications/WeChat.app"
TOOL="$DIR/tools/wcdb_key_tool_macos.py"
# 与 wx_notify.py 一致：可写数据都在用户目录，不写回仓库
DATA="${WX_DATA_DIR:-$HOME/Library/Application Support/WeChatNotifier}"
OUT="$DATA/all_keys.json"
CONFIG="$DATA/config.json"
mkdir -p "$DATA"
if [[ ! -f "$CONFIG" && -f "$DIR/packaging/config.default.json" ]]; then
  cp "$DIR/packaging/config.default.json" "$CONFIG"
fi

cd "$DIR"

if [[ "${1:-}" == "--resign" ]]; then
  echo "这一步会退出微信、对微信做 ad-hoc 重签名（去掉 Hardened Runtime），然后重新打开微信。"
  echo "重签名后需要重新扫码登录；微信更新后也需要重新执行。"
  read -r "REPLY?确认继续？[y/N] "
  if [[ "$REPLY" != "y" && "$REPLY" != "Y" ]]; then
    echo "已取消"
    exit 0
  fi
  osascript -e 'tell application "WeChat" to quit' 2>/dev/null || true
  sleep 2
  sudo codesign --force --deep --sign - "$APP"
  open -a WeChat
  echo "微信已重签名并重新启动。请登录微信后，重新运行："
  echo "  $DIR/extract_keys.sh"
  exit 0
fi

if [[ ! -f "$TOOL" ]]; then
  echo "缺少密钥提取工具：$TOOL"
  exit 1
fi

if ! command -v lldb >/dev/null 2>&1; then
  echo "未找到 lldb，请先安装 Xcode Command Line Tools："
  echo "  xcode-select --install"
  exit 1
fi

if ! pgrep -x WeChat >/dev/null 2>&1; then
  echo "微信未运行，请先打开并登录微信。"
  exit 1
fi

if codesign -dv --verbose=4 "$APP" 2>&1 | grep -q 'flags=.*(runtime)'; then
  echo "[错误] 微信当前带 Hardened Runtime，LLDB 无法附加。"
  echo "请先运行下面命令重签名，并按提示重新登录微信："
  echo "  $DIR/extract_keys.sh --resign"
  exit 1
fi

DB_DIR="$(python3 -c 'import json, pathlib, sys; cfg=json.load(open(sys.argv[1])); print(pathlib.Path(cfg["account_dir"]).expanduser() / "db_storage")' "$CONFIG")"
if [[ ! -d "$DB_DIR" ]]; then
  echo "找不到数据库目录：$DB_DIR"
  echo "请检查 config.json 里的 account_dir。"
  exit 1
fi

if [[ -f "$OUT" && ! -w "$OUT" ]]; then
  echo "旧的 all_keys.json 属于 root，需要 sudo 删除后重建。"
  sudo rm -f "$OUT"
fi

echo "正在提取数据库密钥（微信 4.1+ 需要 LLDB 抓 passphrase）..."
echo "首次提取时，请在工具等待期间于微信里【退出登录】再【重新登录】一次。"
echo "如果已经有 passphrase 缓存，则不需要重新登录。"
sudo python3 "$TOOL" extract --db-dir "$DB_DIR" --output "$OUT" --timeout 240

if [[ -f "$OUT" ]]; then
  sudo chown "$(id -u):$(id -g)" "$OUT"
  chmod 600 "$OUT"
  echo "密钥已保存到 $OUT （权限 600，请勿外传）"
else
  echo "未生成 $OUT，请检查上面日志。"
  echo "如提示 task_for_pid / LLDB 附加失败，可尝试："
  echo "  $DIR/extract_keys.sh --resign"
  exit 1
fi
