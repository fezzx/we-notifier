# WeChatNotifier · 微信消息桌面通知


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
