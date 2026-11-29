# WeChatNotifier · 微信消息桌面通知

监听你指定的微信群 / 好友新消息，本机弹系统通知并播放透明背景白猫动画。
支持 **macOS 状态栏 App** 和 **Windows 托盘 App**，两者共用同一套猫动画素材。

> ⚠️ 本项目通过读取本机加密微信数据库实现通知，属于微信规则中的灰色/违规地带。
> 请先阅读 [docs/风控与隐私说明.md](docs/风控与隐私说明.md) 再使用。

## 目录结构

```
wechat-notifier/
├─ README.md                     本文件
├─ .gitignore
├─ docs/                         说明与风险文档
├─ shared/                       两平台共用资源
│  ├─ assets/status_cat.png      托盘/状态栏白猫图标
│  ├─ assets/cat_alpha/          240 张透明 PNG 动画帧（不提交 Git）
│  ├─ assets-source/cat.mp4      绿幕原片（生成帧用）
│  └─ tools/                     素材生成工具（平台无关）
├─ mac/
│  ├─ StatusBarApp/main.swift    状态栏 App 源码
│  ├─ wx_notify.py               macOS 后台监听器
│  ├─ extract_keys.sh            密钥提取入口
│  ├─ tools/                     macOS 密钥工具
│  └─ packaging/                 DMG 打包脚本与默认配置
└─ windows/
   ├─ src/                       PyQt5 托盘 App + 监听器
   ├─ tools/                     Windows 密钥工具
   ├─ defaults/                  默认配置模板
   └─ build.spec / 一键打包.bat  PyInstaller 打包
```

## 快速开始

- **macOS**：阅读 [docs/使用说明-mac.md](docs/使用说明-mac.md)，完整版见 `mac/packaging/使用说明.txt`。
  构建命令：`zsh mac/packaging/build.sh`
- **Windows**：阅读 [docs/使用说明-windows.md](docs/使用说明-windows.md)，完整版见 `windows/使用说明.txt`。
  打包命令：双击 `windows/一键打包.bat`。

两个平台在首次使用时都需要**提取本机微信数据库密钥**。密钥文件等同于你全部聊天记录的解密能力，
**绝对不要提交到 Git 或上传网盘**。

## 维护提醒

- `mac/wx_notify.py` 与 `windows/src/wx_notify.py` 是两份分叉实现，修 bug 时需要两边同步。
- 猫动画素材只保留一份在 `shared/assets/`，两个打包脚本都会复制到各自的分发包中。
- 微信更新后通常不需要重新提取密钥；具体判断见 [docs/风控与隐私说明.md](docs/风控与隐私说明.md)。
