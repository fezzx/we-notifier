#!/usr/bin/env python3
"""微信消息通知 · Windows 托盘应用（PyQt5）。

功能与 macOS 版一致：
  - 托盘白猫图标，左键打开主面板，右键菜单：打开主面板 / 关闭猫动画 / 退出程序
  - 主面板顶部 7 项状态检查，底部 4 个等宽按钮：启动监听 / 停止监听 / 刷新状态 / 选择对象
  - 自动监听：每 2.5 秒检查状态，微信已登录 + 密钥就绪 + 已选对象时自动启动/自愈监听
  - 从本机微信通讯录加载好友/群，勾选后写回 config.json，自动重启监听
  - 收到新消息时播放透明 PNG 序列帧白猫动画，20fps 无限循环，直到手动点 ✕ 关闭
  - 开机自启（注册表 HKCU Run）；手动「停止监听」会暂停本次自动启动，可从托盘菜单恢复
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt, QTimer

# ---------------------------------------------------------------- 路径常量
def app_dir() -> Path:
    """PyInstaller 打包后为 _MEIPASS；源码运行为脚本所在目录。"""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))

RES = app_dir()                                  # 只读资源根
LISTENER = RES / "wx_notify.py"                  # 监听脚本（打包后由 spec 放入根）
CONFIG_DEFAULT = RES / "defaults" / "config.json"
ICON_PATH = RES / "status_cat.png"
FRAME_DIR = RES / "cat_alpha"

DATA = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "WeChatNotifier"
CONFIG_PATH = DATA / "config.json"
KEYS_PATH = DATA / "all_keys.json"
STATE_PATH = DATA / "state.json"
SIGNAL_PATH = DATA / "notify_signal.jsonl"
LOG_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "WeChatNotifier" / "logs"

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "WeChatNotifier"
APP_NAME = "微信消息通知"


def ensure_data() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.is_file() and CONFIG_DEFAULT.is_file():
        CONFIG_PATH.write_text(CONFIG_DEFAULT.read_text(encoding="utf-8"), encoding="utf-8")
    SIGNAL_PATH.touch(exist_ok=True)


def log(name: str, msg: str) -> None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with (LOG_DIR / f"{name}.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def run_cmd(args: list[str], timeout: int = 15) -> tuple[str, int]:
    """同步运行命令，返回 (合并输出, 退出码)。"""
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
        return out, p.returncode
    except Exception as exc:
        return str(exc), -1


def listener_cmd(subcommand: str) -> list[str]:
    """构造监听子进程的命令行。

    打包版里 sys.executable 是 app.exe 自己，重新带参数启动会再开一个 GUI，
    所以用隐藏的 --listener 模式让同一个 exe 作为监听器运行。
    源码版直接用当前 Python 解释器 + 脚本路径。
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, "--listener", subcommand]
    return [sys.executable, "-u", str(LISTENER), subcommand]


def _listener_marker() -> str:
    """用于进程查询的命令行特征（打包/源码两种模式都覆盖）。"""
    return "wx_notify.py run" if not getattr(sys, "frozen", False) else "--listener run"


def listener_running() -> bool:
    marker = _listener_marker()
    out, _ = run_cmd(["wmic", "process", "get", "commandline"], 8)
    if marker in out:
        return True
    # wmic 在新版 Windows 可能缺失，退回 PowerShell
    out, _ = run_cmd(["powershell", "-NoProfile", "-Command",
                      "Get-CimInstance Win32_Process | "
                      "Select-Object -ExpandProperty CommandLine"], 10)
    return marker in out


def listener_pids() -> list[int]:
    """找出后台监听进程 PID。

    注意：查询命令自身的命令行里也含有 '--listener run' 字面量，
    因此必须同时校验 ExecutablePath 就是本程序/解释器，避免把
    PowerShell 查询进程误当成监听器杀掉。
    """
    pids: list[int] = []
    # 查询命令自身的命令行也含有 marker，所以必须在 PowerShell 端
    # 校验 ExecutablePath 就是本程序/解释器，才不会误杀查询进程。
    needle = "--listener run" if getattr(sys, "frozen", False) else "wx_notify.py run"
    exe = str(Path(sys.executable).resolve()).replace("'", "''").lower()
    ps = (
        "$n = '" + needle + "'; $e = '" + exe + "'; "
        "Get-CimInstance Win32_Process | "
        "Where-Object { $_.CommandLine -and $_.CommandLine.Contains($n) "
        "and $_.ExecutablePath -and $_.ExecutablePath.ToLower() -eq $e } | "
        "ForEach-Object { $_.ProcessId }"
    )
    out, _ = run_cmd(["powershell", "-NoProfile", "-Command", ps], 10)
    current = os.getpid()
    for line in out.splitlines():
        s = line.strip()
        if s.isdigit() and int(s) != current:
            pids.append(int(s))
    return pids


def autostart_enabled() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, RUN_NAME)
            return bool(value)
    except Exception:
        return False


def set_autostart(enable: bool) -> str | None:
    try:
        import winreg
        exe = Path(sys.executable)
        if getattr(sys, "frozen", False):
            command = f'"{exe.resolve()}"'
        else:
            command = f'"{sys.executable}" "{Path(__file__).resolve()}"'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, RUN_NAME)
                except FileNotFoundError:
                    pass
        return None
    except Exception as exc:
        return str(exc)


def wechat_running() -> bool:
    out, _ = run_cmd(["tasklist", "/FI", "IMAGENAME eq Weixin.exe", "/NH"], 8)
    if "Weixin.exe" in out:
        return True
    out, _ = run_cmd(["tasklist", "/FI", "IMAGENAME eq WeChat.exe", "/NH"], 8)
    return "WeChat.exe" in out


# ---------------------------------------------------------------- 微信登录状态
def _status_xwechat_root() -> Path | None:
    """轻量定位微信 4.x 数据根目录（与 wx_notify.find_xwechat_root 同逻辑）。"""
    candidates: list[Path] = []
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        cfg = Path(appdata) / "Tencent" / "xwechat" / "config"
        if cfg.is_dir():
            for ini in cfg.glob("*.ini"):
                try:
                    text = ini.read_text(encoding="utf-8").strip()
                except UnicodeDecodeError:
                    try:
                        text = ini.read_text(encoding="gbk").strip()
                    except Exception:
                        continue
                except Exception:
                    continue
                if text:
                    p = Path(text).expanduser()
                    if p.is_dir():
                        candidates.append(p)
    docs = Path.home() / "Documents" / "xwechat_files"
    if docs.is_dir():
        candidates.append(docs)
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda p: max((d.stat().st_mtime for d in p.glob("*/db_storage")), default=p.stat().st_mtime),
    )


def _status_message_db() -> Path | None:
    """取当前（最近使用）账号下最新的一条消息库文件。"""
    root = _status_xwechat_root()
    if root is None:
        return None
    try:
        accounts = [d for d in root.iterdir() if d.is_dir() and (d / "db_storage").is_dir()]
    except OSError:
        return None
    if not accounts:
        return None
    account = max(accounts, key=lambda d: d.stat().st_mtime)
    msg = account / "db_storage" / "message"
    if not msg.is_dir():
        return None
    try:
        dbs = list(msg.glob("*.db")) + list(msg.glob("*.db-wal"))
    except OSError:
        return None
    return max(dbs, key=lambda p: p.stat().st_mtime) if dbs else None


def _file_exclusively_locked(path: Path) -> bool:
    """独占打开失败且错误码为 32（共享冲突）→ 文件被微信持有 → 已登录。

    Windows 没有 lsof，但可以用 CreateFileW(dwShareMode=0) 探测：
    微信登录后会保持消息库连接，独占打开必然冲突；停在登录界面时
    数据库未打开，独占打开会成功。
    """
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateFileW.restype = ctypes.c_void_p
        k32.GetLastError.restype = ctypes.c_uint32
        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        OPEN_EXISTING = 3
        handle = k32.CreateFileW(
            str(path), GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None
        )
        if handle in (None, ctypes.c_void_p(-1).value):
            return k32.GetLastError() == 32  # ERROR_SHARING_VIOLATION
        k32.CloseHandle(ctypes.c_void_p(handle))
        return False
    except Exception:
        return False


def wechat_login_state(running: bool | None = None) -> str:
    """返回 '已登录' / '未登录' / '未知'，供状态检查行展示。"""
    if running is None:
        running = wechat_running()
    if not running:
        return "未登录"
    db = _status_message_db()
    if db is None:
        # 进程在跑但还没有账号数据库，通常是停在扫码/登录界面
        return "未登录"
    return "已登录" if _file_exclusively_locked(db) else "未登录"


def keys_count() -> int:
    try:
        raw = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
        return sum(1 for k, v in raw.items() if not str(k).startswith("_"))
    except Exception:
        return 0


def configured_targets() -> list[str]:
    """返回真正填了名字/账号的监听对象，过滤默认模板里的空占位项。"""
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []
    names: list[str] = []
    for t in cfg.get("targets", []):
        if not isinstance(t, dict):
            continue
        label = str(t.get("name") or "").strip() or str(t.get("username") or "").strip()
        if not label or label.startswith("请填写"):
            continue
        names.append(f"{'群' if t.get('type') == 'group' else '好友'}·{label}")
    for key, prefix in (("group_name", "群"), ("friend_name", "好友")):
        label = str(cfg.get(key) or "").strip()
        if label and not label.startswith("请填写"):
            names.append(f"{prefix}·{label}")
    return names


# ---------------------------------------------------------------- 动画
class PetWindow(QtWidgets.QWidget):
    """无边框、透明、置顶的动画窗口；内部播放透明 PNG 帧，直到手动关闭。"""

    closed = QtCore.pyqtSignal()

    def __init__(self, message: str):
        super().__init__(None)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)

        self.frames: list[QtGui.QPixmap] = []
        if FRAME_DIR.is_dir():
            for name in sorted(FRAME_DIR.glob("f*.png")):
                pm = QtGui.QPixmap(str(name))
                if not pm.isNull():
                    self.frames.append(pm)
        self.index = 0
        self.count = 1

        # 屏幕中央，约 72% 屏宽，最大 1300
        screen = QtWidgets.QApplication.primaryScreen().availableGeometry()
        vw = min(max(int(screen.width() * 0.72), 680), 1300)
        vh = int(vw * 9 / 16)
        self.setGeometry(screen.center().x() - vw // 2, screen.center().y() - vh // 2, vw, vh)

        # 消息卡片（顶部居中胶囊）
        self.badge = QtWidgets.QLabel(self)
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setStyleSheet(
            "background: rgba(246,246,246,0.94); color: #222; border-radius: 17px;"
            "border: 1px solid rgba(0,0,0,0.12); font-size: 13px; font-weight: 600;"
        )
        bw = min(self.width() - 96, 420)
        self.badge.setGeometry((self.width() - bw) // 2, 14, bw, 34)
        self.set_message(message)

        # 关闭角标（右上角圆形 ✕）
        self.close_btn = QtWidgets.QPushButton("✕", self)
        self.close_btn.setFixedSize(30, 30)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setStyleSheet(
            "background: rgba(0,0,0,0.58); color: white; border-radius: 15px;"
            "font-size: 14px; font-weight: bold; border: none;"
        )
        self.close_btn.setToolTip("关闭动画")
        self.close_btn.clicked.connect(self.close_animation)
        self.close_btn.move(self.width() - 42, 12)
        self.close_btn.raise_()

        # 动画本体不拦截鼠标，只有 ✕ 可点
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.close_btn.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents, False)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.next_frame)
        if len(self.frames) > 1:
            self.timer.start(50)   # 20fps

    def paintEvent(self, event):
        if not self.frames:
            return
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        pm = self.frames[self.index % len(self.frames)]
        # 保持比例，居中铺满
        scaled = pm.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        painter.drawPixmap((self.width() - scaled.width()) // 2,
                           (self.height() - scaled.height()) // 2, scaled)

    def next_frame(self):
        self.index = (self.index + 1) % len(self.frames)
        self.update()

    def set_message(self, message: str):
        clean = " ".join(str(message or "").split())
        base = "微信新消息" if not clean else "💬  " + clean[:36]
        text = f"{base}   ·   共 {self.count} 条" if self.count > 1 else base
        self.badge.setText(text)

    def update_message(self, message: str):
        self.count += 1
        self.set_message(message)
        self.showNormal()
        self.raise_()

    def close_animation(self):
        self.timer.stop()
        self.hide()
        self.closed.emit()


class AnimationController(QtCore.QObject):
    """持有唯一的动画窗口；播放期间新消息只更新卡片，不重启循环。"""

    def __init__(self):
        super().__init__()
        self.window: PetWindow | None = None

    def show(self, message: str):
        if self.window is not None and self.window.isVisible():
            self.window.update_message(message)
            return
        if self.window is not None:
            try:
                self.window.closed.disconnect()
            except Exception:
                pass
            self.window.close()
        self.window = PetWindow(message)
        self.window.closed.connect(self._on_closed)
        self.window.show()
        log("animation", f"play frames={len(self.window.frames)}")

    def _on_closed(self):
        log("animation", "closed")

    def close(self):
        if self.window is not None:
            self.window.close_animation()
            self.window = None


# ---------------------------------------------------------------- 勾选器
class TargetPicker(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择监听对象")
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.resize(560, 540)
        self.all_items: list[dict] = []
        self.filtered: list[dict] = []
        self.selected: set[str] = set()
        self.legacy_names: list[str] = []
        self._build()
        self._load_selection()
        QtCore.QTimer.singleShot(0, self._load_contacts)

    def _build(self):
        lay = QtWidgets.QVBoxLayout(self)
        tip = QtWidgets.QLabel("列表来自本机微信通讯录，勾选后点「保存」即可，无需手写配置文件。")
        tip.setStyleSheet("color: #666;")
        lay.addWidget(tip)

        top = QtWidgets.QHBoxLayout()
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("搜索名称或 username")
        self.search.textChanged.connect(self._apply_filter)
        top.addWidget(self.search, 3)
        self.kind = QtWidgets.QComboBox()
        self.kind.addItems(["全部", "群聊", "好友"])
        self.kind.currentIndexChanged.connect(self._apply_filter)
        top.addWidget(self.kind, 1)
        lay.addLayout(top)

        self.list = QtWidgets.QListWidget()
        self.list.itemDoubleClicked.connect(self._toggle_item)
        lay.addWidget(self.list, 1)

        self.status = QtWidgets.QLabel("正在读取微信通讯录…")
        self.status.setStyleSheet("color: #666;")
        lay.addWidget(self.status)

        hint = QtWidgets.QLabel("搜索支持名称或 username；双击整行也可勾选。")
        hint.setStyleSheet("color: #666;")
        lay.addWidget(hint)

        btns = QtWidgets.QHBoxLayout()
        cancel = QtWidgets.QPushButton("取消")
        cancel.clicked.connect(self.reject)
        save = QtWidgets.QPushButton("保存")
        save.setDefault(True)
        save.clicked.connect(self._save)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

    def _load_selection(self):
        self.selected.clear()
        self.legacy_names.clear()
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        for t in cfg.get("targets", []):
            if not isinstance(t, dict):
                continue
            user = str(t.get("username") or "").strip()
            typ = "group" if str(t.get("type") or t.get("kind") or "") == "group" else "friend"
            if user:
                self.selected.add(f"{typ}:{user}")
            name = str(t.get("name") or "").strip()
            if name:
                self.legacy_names.append(name)
        for key in ("group_name", "friend_name"):
            name = str(cfg.get(key) or "").strip()
            if name and not name.startswith("请填写"):
                self.legacy_names.append(name)

    def _load_contacts(self):
        out, code = run_cmd(listener_cmd("list-targets"), 90)
        obj = None
        start = out.find('{"ok"')
        if start >= 0:
            try:
                obj = json.loads(out[start:out.rfind("}") + 1])
            except Exception:
                pass
        if not obj or not obj.get("ok"):
            self.status.setText("读取失败：" + str((obj or {}).get("error", out[:160])))
            return
        self.all_items = [
            {"type": "group" if it.get("type") == "group" else "friend",
             "name": it.get("name", ""), "username": it.get("username", "")}
            for it in obj.get("items", []) if it.get("name") and it.get("username")
        ]
        self.all_items.sort(key=lambda x: (0 if x["type"] == "group" else 1, x["name"]))
        for item in self.all_items:
            if item["name"] in self.legacy_names:
                self.selected.add(self._key(item))
        self._apply_filter()

    @staticmethod
    def _key(item: dict) -> str:
        return f"{item['type']}:{item['username']}"

    def _apply_filter(self):
        q = self.search.text().strip().lower()
        kind = self.kind.currentIndex()
        self.filtered = [
            it for it in self.all_items
            if (kind == 0 or (kind == 1 and it["type"] == "group")
                or (kind == 2 and it["type"] == "friend"))
            and (not q or q in (it["name"] + " " + it["username"]).lower())
        ]
        self.list.clear()
        for it in self.filtered:
            label = ("群" if it["type"] == "group" else "好友")
            display = f"[{label}] {it['name']}   ·   {it['username']}"
            item = QtWidgets.QListWidgetItem(display)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if self._key(it) in self.selected else Qt.Unchecked)
            item.setData(Qt.UserRole, it)
            self.list.addItem(item)
        self._update_status()

    def _toggle_item(self, item):
        it = item.data(Qt.UserRole)
        key = self._key(it)
        if key in self.selected:
            self.selected.remove(key)
            item.setCheckState(Qt.Unchecked)
        else:
            self.selected.add(key)
            item.setCheckState(Qt.Checked)
        self._update_status()

    def _update_status(self):
        groups = sum(1 for k in self.selected if k.startswith("group:"))
        self.status.setText(
            f"显示 {len(self.filtered)} 项 · 已选 {len(self.selected)} 个"
            f"（群 {groups} / 好友 {len(self.selected) - groups}）"
        )

    def _save(self):
        chosen = [it for it in self.all_items if self._key(it) in self.selected]
        if not chosen:
            r = QtWidgets.QMessageBox.question(
                self, "未选择任何对象", "保存后将不监听任何会话，确定继续吗？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
            if r != QtWidgets.QMessageBox.Yes:
                return
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "无法读取配置", str(exc))
            return
        old = cfg.get("targets", [])
        new_targets = []
        for it in chosen:
            entry = next((o for o in old if isinstance(o, dict)
                          and str(o.get("username") or "") == it["username"]), {})
            entry.update({"type": it["type"], "name": it["name"], "username": it["username"]})
            new_targets.append(entry)
        cfg["targets"] = new_targets
        for k in ("group_name", "friend_name", "group_username", "friend_username"):
            cfg[k] = ""
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        # 保存对象后统一交给主面板恢复自动监听，避免和自动检查抢启动
        for pid in listener_pids():
            run_cmd(["taskkill", "/PID", str(pid), "/F"], 8)
        out, code = run_cmd(listener_cmd("init"), 90)
        if code == 0:
            panel = self.parent()
            if isinstance(panel, MainPanel):
                panel.set_auto_start(True)
                QtCore.QTimer.singleShot(300, lambda: panel.start_listener(silent=True))
            msg = "新配置已写入，监听将自动启动。"
        else:
            msg = "配置已写入，但游标初始化失败：" + out[:160]
        QtWidgets.QMessageBox.information(self, f"已保存 {len(chosen)} 个监听对象", msg)
        self.accept()

    def _start_listener(self):
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            logfile = (LOG_DIR / "listener.log").open("a", encoding="utf-8")
            subprocess.Popen(
                listener_cmd("run"),
                cwd=str(DATA), stdout=logfile, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            log("panel", f"start failed: {exc}")


# ---------------------------------------------------------------- 主面板
class MainPanel(QtWidgets.QWidget):
    def __init__(self, anim: AnimationController):
        super().__init__()
        self.anim = anim
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.resize(470, 410)
        self.status_values: list[QtWidgets.QLabel] = []
        self.status_dots: list[QtWidgets.QLabel] = []
        self.auto_start_enabled = True
        self._last_auto_reason = ""
        self._build()
        self.refresh()

    def _build(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(6)

        title = QtWidgets.QLabel("状态检查")
        title.setStyleSheet("font-weight: bold; font-size: 12px;")
        root.addWidget(title)

        titles = ["微信客户端", "数据库密钥", "监听目标", "游标状态", "Python 环境", "监听进程", "开机自启"]
        for i, t in enumerate(titles):
            row = QtWidgets.QHBoxLayout()
            dot = QtWidgets.QLabel("●")
            dot.setStyleSheet("color: #888;")
            row.addWidget(dot, 0)
            name = QtWidgets.QLabel(t)
            name.setStyleSheet("color: #666; font-size: 12px;")
            name.setFixedWidth(78)
            row.addWidget(name, 0)
            value = QtWidgets.QLabel("检查中…")
            value.setStyleSheet("font-size: 12px;")
            value.setToolTip(name.text())
            row.addWidget(value, 1)
            root.addLayout(row)
            self.status_dots.append(dot)
            self.status_values.append(value)
            # 可点击行
            for widget in (dot, name, value):
                widget.mousePressEvent = lambda e, idx=i: self._on_status_click(idx)

        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.HLine)
        root.addWidget(sep)

        recent_title = QtWidgets.QLabel("最近通知")
        recent_title.setStyleSheet("font-weight: bold; font-size: 12px;")
        root.addWidget(recent_title)
        self.recent = QtWidgets.QLabel("暂无通知记录")
        self.recent.setStyleSheet("color: #666; font-size: 11px;")
        self.recent.setWordWrap(True)
        root.addWidget(self.recent, 1)

        btns = QtWidgets.QHBoxLayout()
        btns.setSpacing(8)
        self.start_btn = QtWidgets.QPushButton("启动监听")
        self.start_btn.setToolTip("手动启动会同时恢复自动启动监听")
        self.stop_btn = QtWidgets.QPushButton("停止监听")
        self.stop_btn.setToolTip("手动停止会暂停本次自动启动，可在托盘菜单恢复")
        refresh_btn = QtWidgets.QPushButton("刷新状态")
        pick_btn = QtWidgets.QPushButton("选择对象")
        for b in (self.start_btn, self.stop_btn, refresh_btn, pick_btn):
            b.setFixedHeight(38)
            btns.addWidget(b)
        self.start_btn.clicked.connect(lambda: self.start_listener(silent=False))
        self.stop_btn.clicked.connect(self.stop_listener)
        refresh_btn.clicked.connect(self.refresh)
        pick_btn.clicked.connect(self.open_picker)
        root.addLayout(btns)

    def _on_status_click(self, idx: int):
        if idx == 1:
            self.run_first_setup()
        elif idx == 3:
            self.init_cursor()
        elif idx == 6:
            self.toggle_autostart()

    def refresh(self):
        items = self._check_states()
        for i, (value, ok) in enumerate(items):
            if i >= len(self.status_values):
                break
            self.status_values[i].setText(value)
            self.status_dots[i].setStyleSheet("color: #2fa84f;" if ok else "color: #d64545;")
        self.recent.setText(self._last_notice())
        running = listener_running()
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    def _check_states(self):
        items = []
        running = wechat_running()
        client_value = ("运行中 · " + wechat_login_state(running)) if running else "未运行"
        items.append((client_value, running))

        n = keys_count()
        items.append((f"已就绪 ({n} 个库密钥)" if n else "未提取，点本行运行首次设置", n > 0))

        names = configured_targets()
        target = "、".join(names)
        if len(target) > 30:
            target = target[:29] + "…"
        items.append((target or "未配置", bool(names)))

        cursors = 0
        try:
            state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            cursors = len(state.get("cursors", {}))
        except Exception:
            pass
        if cursors:
            items.append((f"已初始化 ({cursors} 个目标)", True))
        elif names:
            # 监听器在 run 时会自动初始化游标，不需要用户手动点
            items.append(("启动后自动初始化（不回放历史）", True))
        else:
            items.append(("未初始化（请先选择对象）", False))

        py_ok = LISTENER.is_file()
        items.append(("正常（内嵌 Python）" if py_ok else "缺少监听脚本", py_ok))

        lst = listener_running()
        items.append(("运行中" if lst else "未运行", lst))
        auto = autostart_enabled()
        items.append(("已启用（点此关闭）" if auto else "未启用（点此开启）", auto))
        return items

    def _last_notice(self) -> str:
        try:
            lines = [ln for ln in SIGNAL_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
            if not lines:
                return "暂无通知记录"
            obj = json.loads(lines[-1])
            ts = time.strftime("%m-%d %H:%M:%S", time.localtime(float(obj.get("ts", 0))))
            return f"{ts}  {str(obj.get('body', ''))[:60]}"
        except Exception:
            return "暂无通知记录"

    def set_auto_start(self, enabled: bool):
        enabled = bool(enabled)
        if enabled != self.auto_start_enabled:
            log("autostart", "自动启动监听已开启" if enabled else "自动启动监听已暂停")
        self.auto_start_enabled = enabled
        if enabled:
            # 重新开启时立刻检查一次，不必等下一个轮询周期
            QtCore.QTimer.singleShot(200, self.try_auto_start)

    def try_auto_start(self):
        """状态齐备就自动拉起监听；监听器崩溃后也会自愈重启。"""
        if not self.auto_start_enabled or listener_running():
            return
        reasons: list[str] = []
        if not wechat_running():
            reasons.append("微信未运行")
        if keys_count() <= 0:
            reasons.append("尚未提取数据库密钥")
        if not configured_targets():
            reasons.append("尚未选择监听对象")
        if not LISTENER.is_file():
            reasons.append("缺少监听脚本")
        if reasons:
            reason = "；".join(reasons)
            if reason != self._last_auto_reason:
                log("autostart", f"等待条件：{reason}")
                self._last_auto_reason = reason
            return
        self._last_auto_reason = ""
        log("autostart", "条件满足，自动启动监听")
        self.start_listener(silent=True)

    def start_listener(self, silent: bool = False):
        if not silent:
            # 用户主动点「启动监听」= 恢复自动启动
            self.set_auto_start(True)
        if listener_running():
            self.refresh()
            return
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            logfile = (LOG_DIR / "listener.log").open("a", encoding="utf-8")
            subprocess.Popen(
                listener_cmd("run"),
                cwd=str(DATA), stdout=logfile, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            QtCore.QTimer.singleShot(700, self.refresh)
        except Exception as exc:
            if silent:
                log("autostart", f"自动启动失败：{exc}")
            else:
                QtWidgets.QMessageBox.warning(self, "启动失败", str(exc))

    def stop_listener(self):
        # 手动停止 = 暂停自动启动，避免刚停掉就被自动检查拉起来
        self.set_auto_start(False)
        for pid in listener_pids():
            run_cmd(["taskkill", "/PID", str(pid), "/F"], 8)
        QtCore.QTimer.singleShot(400, self.refresh)

    def open_picker(self):
        dlg = TargetPicker(self)
        dlg.exec_()
        self.refresh()

    def run_first_setup(self):
        bat = RES / "首次设置.bat"
        if not bat.is_file():  # 源码运行时 bat 在上一级 windows/ 目录
            bat = RES.parent / "首次设置.bat"
        if not bat.is_file():
            QtWidgets.QMessageBox.information(self, "找不到首次设置脚本", str(bat))
            return
        try:
            os.startfile(str(bat))   # noqa: S606 - Windows 打开脚本
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "无法打开首次设置", str(exc))

    def init_cursor(self):
        if listener_running():
            QtWidgets.QMessageBox.information(self, "请先停止监听", "监听运行中重置游标会冲突，请先点「停止监听」。")
            return
        self.status_values[3].setText("正在初始化游标…")
        out, code = run_cmd(listener_cmd("init"), 90)
        if code != 0:
            QtWidgets.QMessageBox.warning(self, "初始化失败", out[:400])
        self.refresh()

    def toggle_autostart(self):
        err = set_autostart(not autostart_enabled())
        if err:
            QtWidgets.QMessageBox.warning(self, "开机自启设置失败", err)
        QtCore.QTimer.singleShot(300, self.refresh)


# ---------------------------------------------------------------- 托盘
class TrayApp(QtWidgets.QApplication):
    def __init__(self, argv):
        super().__init__(argv)
        self.setQuitOnLastWindowClosed(False)
        self.anim = AnimationController()
        self.panel = MainPanel(self.anim)
        self.tray = QtWidgets.QSystemTrayIcon(self._icon(), self)
        self.tray.setToolTip(APP_NAME + "（左键面板 · 右键菜单）")
        self.tray.activated.connect(self._on_activated)
        menu = QtWidgets.QMenu()
        menu.addAction("打开主面板", self.show_panel)
        self.auto_action = QtWidgets.QAction("自动启动监听", self)
        self.auto_action.setCheckable(True)
        self.auto_action.setChecked(self.panel.auto_start_enabled)
        self.auto_action.toggled.connect(self.panel.set_auto_start)
        menu.addAction(self.auto_action)
        menu.addAction("关闭猫动画", self.anim.close)
        menu.addSeparator()
        menu.addAction("退出程序", self.quit_all)
        self.tray.setContextMenu(menu)
        self.tray.show()

        # 监听信号文件（每 300ms 检查新增行）
        self.signal_offset = SIGNAL_PATH.stat().st_size if SIGNAL_PATH.exists() else 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._read_signals)
        self.timer.start(300)

        # 每 2.5 秒检查一次状态；条件齐备就自动启动/自愈监听
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self._auto_tick)
        self.auto_timer.start(2500)
        QtCore.QTimer.singleShot(1200, self._auto_tick)

    def _auto_tick(self):
        if self.auto_action.isChecked() != self.panel.auto_start_enabled:
            self.auto_action.setChecked(self.panel.auto_start_enabled)
        # 面板开着时同步刷新状态显示（含微信登录状态），否则会一直停留旧值
        if self.panel.isVisible():
            self.panel.refresh()
        self.panel.try_auto_start()

    def _icon(self) -> QtGui.QIcon:
        if ICON_PATH.is_file():
            return QtGui.QIcon(str(ICON_PATH))
        # 兜底：画一个白色圆角方块
        pm = QtGui.QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setBrush(Qt.white)
        p.drawRoundedRect(8, 8, 48, 48, 12, 12)
        p.end()
        return QtGui.QIcon(pm)

    def _on_activated(self, reason):
        if reason in (QtWidgets.QSystemTrayIcon.Trigger, QtWidgets.QSystemTrayIcon.DoubleClick):
            self.show_panel()

    def show_panel(self):
        if self.auto_action.isChecked() != self.panel.auto_start_enabled:
            self.auto_action.setChecked(self.panel.auto_start_enabled)
        self.panel.refresh()
        self.panel.show()
        self.panel.raise_()

    def _read_signals(self):
        try:
            size = SIGNAL_PATH.stat().st_size
            if size < self.signal_offset:
                self.signal_offset = 0
            with SIGNAL_PATH.open("rb") as fh:
                fh.seek(self.signal_offset)
                data = fh.read()
                self.signal_offset = fh.tell()
            for line in data.decode("utf-8", "replace").splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    body = obj.get("body")
                except Exception:
                    continue
                if body:
                    self.anim.show(body)
                    self.panel.refresh()
        except Exception:
            pass

    def quit_all(self):
        self.anim.close()
        for pid in listener_pids():
            run_cmd(["taskkill", "/PID", str(pid), "/F"], 8)
        self.tray.hide()
        self.quit()


def run_setup_mode() -> None:
    """打包版的隐藏首次设置模式：app.exe --setup 直接运行内置密钥提取器。

    wcdb_key_tool_windows.py 只用标准库，可作为数据文件随包分发后用 runpy 执行，
    不要求用户另外安装 Python。
    """
    ensure_data()
    hunter = RES / "wcdb_key_tool_windows.py"
    if not hunter.is_file():
        log("setup", f"missing key hunter: {hunter}")
        sys.exit(1)
    # 手动导入：app.exe --setup-import <path>
    if len(sys.argv) > 1 and sys.argv[1] == "--setup-import":
        src = Path(sys.argv[2]).expanduser() if len(sys.argv) > 2 else None
        if not src or not src.is_file():
            print(f"[失败] 文件不存在：{src}")
            sys.exit(1)
        import shutil
        shutil.copy2(src, KEYS_PATH)
        print(f"[OK] 已导入密钥到：{KEYS_PATH}")
        return
    sys.argv = [str(hunter), "extract", "--output", str(KEYS_PATH)]
    import runpy
    try:
        runpy.run_path(str(hunter), run_name="__main__")
    except SystemExit:
        raise
    except Exception as exc:
        log("setup", f"crashed: {type(exc).__name__}: {exc}")


def run_listener_mode() -> None:
    """打包版的隐藏监听模式：app.exe --listener run/init/... 直接运行内置监听脚本。"""
    ensure_data()
    subcommand = sys.argv[2] if len(sys.argv) > 2 else "run"
    script = LISTENER
    if not script.is_file():
        log("listener", f"missing script: {script}")
        sys.exit(1)
    # 让监听脚本从 app.exe --listener <cmd> 里还原出 argv = [script, cmd]
    sys.argv = [str(script), subcommand]
    import runpy
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit:
        raise
    except Exception as exc:
        log("listener", f"crashed: {type(exc).__name__}: {exc}")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--listener":
        run_listener_mode()
        return
    if len(sys.argv) > 1 and sys.argv[1] in ("--setup", "--setup-import"):
        run_setup_mode()
        return
    ensure_data()
    # 单实例保护：Windows 用命名互斥体。必须设置 argtypes/restype，
    # 否则 64 位下指针会被截断，互斥体失效。
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW(None, False, "Local\\WeChatNotifier_SingleInstance")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log("autostart", "duplicate instance, quitting")
        sys.exit(0)
    app = TrayApp(sys.argv)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
