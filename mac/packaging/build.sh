#!/bin/zsh
# 构建可分发的 WeChatNotifier.app + DMG。
# 只在本机运行；产物在 dist/。
set -euo pipefail

ROOT="${0:A:h:h:h}"          # 仓库根
MAC="$ROOT/mac"
SHARED="$ROOT/shared"
PACK="$MAC/packaging"
DIST="$ROOT/dist"
APP="$DIST/WeChatNotifier.app"
RES="$APP/Contents/Resources"
CONDA="/Users/xianxiaoge/miniconda3/miniconda3"
PYDIR="$CONDA/lib/python3.12"
SP="$PYDIR/site-packages"

echo "==> 清理旧产物"
rm -rf "$DIST"
mkdir -p "$APP/Contents/MacOS" "$RES"

echo "==> 生成 Info.plist"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key>
    <string>WeChatNotifier</string>
    <key>CFBundleIdentifier</key>
    <string>com.wechatnotifier.statusbar</string>
    <key>CFBundleName</key>
    <string>微信消息通知</string>
    <key>CFBundleDisplayName</key>
    <string>微信消息通知</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.13</string>
    <key>CFBundleVersion</key>
    <string>15</string>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
    <key>LSUIElement</key>
    <true/>
    <key>CFBundleURLTypes</key>
    <array>
        <dict>
            <key>CFBundleURLName</key>
            <string>com.wechatnotifier.statusbar</string>
            <key>CFBundleURLSchemes</key>
            <array>
                <string>wechatnotifier</string>
            </array>
        </dict>
    </array>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
PLIST

echo "==> 编译 Swift 状态栏应用"
swiftc -O "$MAC/StatusBarApp/main.swift" -o "$APP/Contents/MacOS/WeChatNotifier"

echo "==> 复制脚本、默认配置与绿幕抠像透明帧序列"
mkdir -p "$RES/scripts" "$RES/defaults" "$RES/setup" "$RES/media"
if [[ ! -s "$SHARED/assets/cat_alpha/f000.png" ]] || \
   [[ $(ls "$SHARED/assets/cat_alpha"/f*.png 2>/dev/null | wc -l) -lt 200 ]]; then
  echo "缺少 shared/assets/cat_alpha（透明帧序列），请先运行 shared/tools/make_green_alpha.py" >&2
  exit 1
fi
# 唯一动画资源是 1280x720 透明 PNG 帧；绿幕原片 cat.mp4 与旧帧都不随包分发
rm -rf "$RES/media/cat_frames" "$RES/media/cat.mp4" "$RES/media/cat_alpha"
cp -R "$SHARED/assets/cat_alpha" "$RES/media/cat_alpha"
# 状态栏白猫图标（放 Resources 根，Bundle.main.url(forResource:) 直接加载）
cp "$SHARED/assets/status_cat.png" "$RES/status_cat.png"
cp "$MAC/wx_notify.py" "$RES/scripts/wx_notify.py"
cp "$MAC/tools/wcdb_key_tool_macos.py" "$RES/scripts/wcdb_key_tool_macos.py"
cp "$PACK/config.default.json" "$RES/defaults/config.json"
# 内置一份首次设置脚本：由 App 写出到用户目录后再打开，绕开 Gatekeeper 对下载脚本的拦截
cp "$PACK/首次设置.command" "$RES/setup/首次设置.command"
chmod +x "$RES/setup/首次设置.command"

echo "==> 内嵌 Python 运行时（约 50 MB）"
R="$RES/runtime"
mkdir -p "$R/bin" "$R/lib/python3.12/site-packages"
cp "$CONDA/bin/python3.12" "$R/bin/python3"
rsync -a \
  --exclude='site-packages' --exclude='__pycache__' --exclude='test' \
  --exclude='idlelib' --exclude='tkinter' --exclude='turtledemo' \
  --exclude='lib2to3' --exclude='ensurepip' --exclude='pydoc_data' \
  --exclude='*.pyc' \
  "$PYDIR/" "$R/lib/python3.12/"
# 用 rsync 排除 SelfTest / __pycache__：测试样例文件会触发安全策略误判，
# 且运行时并不需要，历史上的 cp -R 在部分环境会被中断。
rsync -a --exclude='SelfTest' --exclude='__pycache__' --exclude='*.pyc' \
  "$SP/Crypto/" "$R/lib/python3.12/site-packages/Crypto/"
rsync -a --exclude='__pycache__' --exclude='*.pyc' \
  "$SP/zstandard/" "$R/lib/python3.12/site-packages/zstandard/"
for n in libbz2 libffi.8 libncursesw.6 libpanelw.6 libcrypto.3 liblzma.5 \
         libsqlite3.0 libssl.3 libz.1 libexpat.1 libreadline.8 \
         libzstd.1.5.6 libtcl8.6 libtk8.6; do
  f="$CONDA/lib/$n.dylib"
  [ -f "$f" ] && cp -L "$f" "$R/lib/$(basename "$f")"
done
cp -L "$CONDA/lib/libzstd.1.5.6.dylib" "$R/lib/libzstd.1.dylib"

echo "==> 验证内嵌运行时"
PYTHONHOME="$R" "$R/bin/python3" -c \
  'import sqlite3, hashlib, ssl, zlib, ctypes; from Crypto.Cipher import AES; import zstandard; print("   runtime OK:", sqlite3.sqlite_version, zstandard.__version__)'
PYTHONHOME="$R" "$R/bin/python3" -m py_compile "$RES/scripts/wx_notify.py" \
  "$RES/scripts/wcdb_key_tool_macos.py"
rm -rf "$RES/scripts/__pycache__"

echo "==> 清理运行时里的本机构建路径"
rm -rf "$R/lib/python3.12/config-3.12-darwin"
find "$R/lib/python3.12" -maxdepth 1 \( -name '*.orig' -o -name '*.pyc' \) -delete
# 用 Python 做文本替换：部分环境下 sed -i '' 的参数解析会失败
"$R/bin/python3" - "$R" <<'PY'
import glob, pathlib, sys
root = pathlib.Path(sys.argv[1])
for p in root.glob("lib/python3.12/_sysconfigdata*.py"):
    text = p.read_text()
    fixed = text.replace("/Users/xianxiaoge/miniconda3/miniconda3", "@WX_RUNTIME@")
    if fixed != text:
        p.write_text(fixed)
        print("   清理路径:", p.name)
PY

echo "==> 可移植性检查"
if strings "$APP/Contents/MacOS/WeChatNotifier" | grep -qF '/Users/xianxiaoge'; then
  echo "   [错误] 二进制仍含本机绝对路径"; exit 1
fi
LEAK="$(grep -rIl '/Users/xianxiaoge' "$APP/Contents/Resources" 2>/dev/null || true)"
if [ -n "$LEAK" ]; then
  echo "   [错误] 资源里仍含本机路径："; echo "$LEAK"; exit 1
fi
echo "   二进制与资源均无本机路径"
PYTHONHOME="$R" "$R/bin/python3" -c \
  'import sqlite3, ssl, ctypes; from Crypto.Cipher import AES; import zstandard; print("   清理后运行时仍可加载")'

echo "==> ad-hoc 签名"
xattr -cr "$APP" 2>/dev/null || true
codesign --force --deep --sign - "$APP"
plutil -lint "$APP/Contents/Info.plist"
codesign -dv "$APP" 2>&1 | grep -E 'Identifier|Signature' | head -3

echo "==> 组装 DMG"
DMGDIR="$DIST/dmg"
mkdir -p "$DMGDIR"
rm -rf "$DMGDIR/WeChatNotifier.app"
# ditto 比 cp -R 更稳，且不会在复制运行时库时触发安全策略误判
ditto "$APP" "$DMGDIR/WeChatNotifier.app"
cp "$PACK/首次设置.command" "$DMGDIR/首次设置.command"
cp "$PACK/使用说明.txt" "$DMGDIR/使用说明.txt"
chmod +x "$DMGDIR/首次设置.command"
ln -s /Applications "$DMGDIR/应用程序" 2>/dev/null || true
hdiutil create -volname "WeChatNotifier" -srcfolder "$DMGDIR" -ov \
  -format UDZO "$DIST/WeChatNotifier.dmg" >/dev/null

echo "==> 同步本机 app 到新版本"
pkill -9 -f 'WeChatNotifier.app/Contents/MacOS/WeChatNotifier' 2>/dev/null || true
sleep 1
rm -rf "$ROOT/WeChatNotifier.app"
cp -R "$APP" "$ROOT/WeChatNotifier.app"

# 若本机已安装到 /Applications，一并同步，避免用户仍在用旧版
if [ -d "/Applications/WeChatNotifier.app" ]; then
  rm -rf "/Applications/WeChatNotifier.app"
  cp -R "$APP" "/Applications/WeChatNotifier.app"
  echo "   已同步 /Applications/WeChatNotifier.app"
fi

echo
echo "==> 完成"
ls -lh "$DIST/WeChatNotifier.dmg"
du -sh "$APP"
echo "DMG: $DIST/WeChatNotifier.dmg"
