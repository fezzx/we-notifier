# macOS 快速上手

完整说明见 [`mac/packaging/使用说明.txt`](../mac/packaging/使用说明.txt)。

## 安装

1. 把 `dist/WeChatNotifier.dmg` 里的 App 拖进「应用程序」。
2. 如提示“来自身份不明的开发者”，右键点 App → 打开，或执行：
   ```
   xattr -cr /Applications/WeChatNotifier.app
   ```
3. 要求 macOS 13+，已安装微信 4.x 并登录，且已安装 Xcode Command Line Tools。

## 首次设置

1. 打开 App，点面板里「数据库密钥」那一行，按提示运行首次设置脚本。
2. macOS 微信 4.1+ 带 Hardened Runtime，脚本会询问是否 ad-hoc 重签名微信：
   - 会退出微信，需要重新扫码登录；
   - 只在**首次抓 passphrase**时需要，日常监听不需要；
   - 重签名后微信的屏幕录制等隐私权限需要重新授权。
3. 成功后生成：
   ```
   ~/Library/Application Support/WeChatNotifier/all_keys.json
   ~/.wcdb-key-tool/wechat-passphrase.json
   ```

## 配置监听对象

点面板「选择对象」，从本机微信通讯录加载好友/群，勾选后保存。
不需要手写 `config.json`。保存后游标自动初始化，不会回放历史消息。

## 自动监听

App 每 2.5 秒自动检查一次状态：微信已登录 + 密钥就绪 + 已选对象 → 自动启动监听；
监听意外退出也会自动拉起。手动点「停止监听」会暂停本次自动启动，
点「启动监听」或右键菜单「自动启动监听」恢复。

新消息会弹系统通知，并在屏幕中央显示透明白猫循环动画，直到手动关闭。

## 常见问题

- **状态栏没图标**：可能被刘海遮挡；再双击一次 App 会弹居中窗口。
- **屏幕录制权限弹窗**：ad-hoc 重签名导致旧 TCC 授权失效，需在系统设置里删除微信后重新授权。
- **微信更新后要不要重提密钥**：通常不用；只要 passphrase 缓存还在，跑一次「首次设置」重新派生即可。
  详细判断见 [风控与隐私说明.md](风控与隐私说明.md)。
