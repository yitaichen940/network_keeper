#!/usr/bin/env python3
"""
NJUST 校园网守护 — 系统托盘版
🟢 在线  🟡 重连中  🔴 离线  ⚫ 已暂停
右击图标 → 当前网络 / 开机自启开关 / 暂停 / 退出
"""

import os
import subprocess
import sys
import threading
import time
from datetime import datetime

from PIL import Image, ImageDraw
import pystray
import requests

import config

# ============================================================
# 日志（轮转，512KB×3）
# ============================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(SCRIPT_DIR, "network_keeper.log")
log = config.setup_logging("Tray", LOG_FILE, console=False)

CHECK_URL = "http://www.baidu.com"


# ============================================================
# 图标
# ============================================================
ICON_SIZE = 64

def _make_icon(color: str) -> Image.Image:
    img = Image.new("RGBA", (ICON_SIZE, ICON_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4, 4, 60, 60], fill=color, outline=(255, 255, 255, 180), width=3)
    return img

ICON_GREEN  = _make_icon("#4caf50")
ICON_YELLOW = _make_icon("#ff9800")
ICON_RED    = _make_icon("#f44336")
ICON_GRAY   = _make_icon("#9e9e9e")

LABELS = {"online": "网络正常", "reconnecting": "正在重连...",
          "offline": "网络断开", "stopped": "已暂停"}


# ============================================================
# 全局状态
# ============================================================
class AppState:
    def __init__(self):
        self.enabled = True
        self.status = "online"
        self.last_change = ""
        self.current_ssid = ""

    @property
    def label(self) -> str:
        return LABELS.get(self.status, self.status)

    @property
    def icon(self):
        return {"online": ICON_GREEN, "reconnecting": ICON_YELLOW,
                "offline": ICON_RED, "stopped": ICON_GRAY}[self.status]


app = AppState()


# ============================================================
# 工具函数
# ============================================================
def check_internet() -> bool:
    try:
        r = requests.get(CHECK_URL, timeout=5, allow_redirects=False)
        if r.status_code == 200:
            return True
        loc = r.headers.get("Location", "")
        if "portal" in loc.lower():
            return False
        return r.status_code < 400
    except requests.RequestException:
        return False


def portal_reachable(portal_base: str) -> bool:
    for _ in range(2):
        try:
            r = requests.get(f"{portal_base}/api/portal/v1/getinfo", timeout=3)
            if r.text and "reply_code" in r.text:
                return True
        except requests.RequestException:
            pass
        time.sleep(1)
    return False


def connect_wifi(ssid: str) -> bool:
    subprocess.run(["netsh", "wlan", "disconnect"],
                   capture_output=True, timeout=10, creationflags=config.NO_WINDOW)
    time.sleep(1)
    result = subprocess.run(
        ["netsh", "wlan", "connect", f"name={ssid}"],
        capture_output=True, text=True, timeout=15,
        encoding="utf-8", errors="replace",
        creationflags=config.NO_WINDOW,
    )
    if result.returncode != 0:
        return False
    time.sleep(6)
    return True


def api_login(network: dict) -> bool:
    payload = {
        "domain": network.get("domain", "default"),
        "username": network["username"],
        "password": network["password"],
    }
    try:
        r = requests.post(
            f"{network['portal_base']}/api/portal/v1/login",
            json=payload, timeout=10,
        )
        if r.text and r.json().get("reply_code") == 0:
            return True
    except Exception:
        pass
    return False


# ============================================================
# 监控线程
# ============================================================
def monitor_loop():
    was_online = True
    cooldown = 0
    fail_streak = 0

    log.info("托盘监控线程启动")
    app.status = "online"

    while True:
        if not app.enabled:
            app.status = "stopped"
            time.sleep(1)
            continue

        try:
            online = check_internet()
            if online:
                if app.status != "online":
                    log.info("网络恢复")
                app.status = "online"
                was_online = True
                fail_streak = 0
                cooldown = max(0, cooldown - 1)
                time.sleep(config.interval())
                continue

            # --- 断网 ---
            app.status = "reconnecting"
            if was_online:
                log.warning(f"[{datetime.now():%H:%M:%S}] 网络断开")
                app.last_change = datetime.now().strftime("%H:%M:%S")
                was_online = False
                cooldown = 0

            if cooldown > 0:
                cooldown -= 1
                time.sleep(config.interval())
                continue

            if fail_streak >= 5:
                log.error(f"连续失败 {fail_streak} 次，休眠 5 分钟")
                app.status = "offline"
                time.sleep(300)
                fail_streak = 0
                continue

            ssid = config.get_current_ssid()
            app.current_ssid = ssid or "未知"
            network = config.find_network(ssid) if ssid else None

            if not network:
                # WiFi 断了 → 扫描附近可用网络，匹配配置
                log.info(f"当前无 WiFi 连接，扫描可用网络...")
                for net in config.get_networks():
                    if connect_wifi(net["ssid"]):
                        ssid = net["ssid"]
                        network = net
                        app.current_ssid = ssid
                        break
                if not network:
                    app.status = "offline"
                    cooldown = 6
                    time.sleep(config.interval())
                    continue

            ntype = network.get("type", "portal")

            if ntype == "wpa":
                if connect_wifi(ssid) and check_internet():
                    fail_streak = 0
                    cooldown = 6
                else:
                    fail_streak += 1
                    cooldown = 3

            elif ntype == "portal":
                portal_ok = portal_reachable(network["portal_base"])
                if not portal_ok:
                    app.status = "offline"
                    if not connect_wifi(ssid):
                        fail_streak += 1
                        cooldown = 3
                        time.sleep(config.interval())
                        continue
                    time.sleep(2)
                    if not portal_reachable(network["portal_base"]):
                        fail_streak += 1
                        cooldown = 3
                        time.sleep(config.interval())
                        continue
                    app.status = "reconnecting"

                # 先试 API 登录（快）
                if api_login(network):
                    fail_streak = 0
                    cooldown = 6
                else:
                    # API 失败 → 浏览器兜底
                    log.info("API 登录失败，尝试浏览器登录...")
                    from network_keeper import browser_login
                    if browser_login(network):
                        fail_streak = 0
                        cooldown = 12
                    else:
                        fail_streak += 1
                        cooldown = 6

        except Exception as e:
            log.error(f"监控异常: {e}")
            time.sleep(config.interval())

        time.sleep(config.interval())


# ============================================================
# 托盘菜单
# ============================================================
def on_toggle_monitor(icon, item):
    app.enabled = not app.enabled
    log.info("监控已" + ("启动" if app.enabled else "停止"))
    icon.update_menu()


def on_toggle_autostart(icon, item):
    current = config.is_autostart_enabled()
    config.set_autostart(not current)
    log.info("开机自启已" + ("关闭" if current else "开启"))
    icon.update_menu()


def on_exit(icon, item):
    log.info("用户退出")
    app.enabled = False
    icon.stop()
    os._exit(0)


def menu_status_text(_item):
    ssid = app.current_ssid or config.get_current_ssid() or "---"
    return f"当前: {ssid} — {app.label}"


def menu_autostart_text(_item):
    return "开机自启: ✓" if config.is_autostart_enabled() else "开机自启: ✗"


def menu_monitor_text(_item):
    return "停止监控" if app.enabled else "启动监控"


def make_menu():
    return pystray.Menu(
        pystray.MenuItem(menu_status_text, lambda _: None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(menu_autostart_text, on_toggle_autostart),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(menu_monitor_text, on_toggle_monitor),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", on_exit),
    )


# ============================================================
# 主入口
# ============================================================
def main():
    log.info("=" * 50)
    log.info("NJUST 校园网守护 (托盘版 v3)")
    nets = config.get_networks()
    log.info(f"已配置 {len(nets)} 个网络: {[n['ssid'] for n in nets]}")
    log.info("=" * 50)

    monitor = threading.Thread(target=monitor_loop, daemon=True)
    monitor.start()

    icon = pystray.Icon("NjustNetwork", menu=make_menu())

    def refresh():
        while True:
            icon.icon = app.icon
            ssid = app.current_ssid or config.get_current_ssid() or ""
            icon.title = f"校园网守护 - {ssid} {app.label}" if ssid else f"校园网守护 - {app.label}"
            time.sleep(2)

    threading.Thread(target=refresh, daemon=True).start()
    icon.run()


if __name__ == "__main__":
    main()
