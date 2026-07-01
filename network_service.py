#!/usr/bin/env python3
"""
NJUST 校园网预登录守护 — API 模式
无需桌面/浏览器，可在 Windows 登录界面之前运行。
支持多网络：portal（web认证）和 wpa（密码连接）。
"""

import os
import subprocess
import sys
import time
from datetime import datetime

import requests

import config

# ============================================================
# 日志（轮转，512KB×3）
# ============================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(SCRIPT_DIR, "network_service.log")
log = config.setup_logging("PreLogin", LOG_FILE, console=False)

CHECK_URL = "http://www.baidu.com"


# ============================================================
# 网络检测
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


# ============================================================
# WiFi 连接
# ============================================================
def _import_wifi_profile(ssid: str):
    xml_path = os.path.join(SCRIPT_DIR, f"Wi-Fi-{ssid}.xml")
    if not os.path.exists(xml_path):
        return
    subprocess.run(
        ["netsh", "wlan", "add", "profile", f"filename={xml_path}", "user=all"],
        capture_output=True, timeout=10, creationflags=config.NO_WINDOW,
    )


def connect_wifi(ssid: str, password: str = "") -> bool:
    log.info(f"连接 WiFi: {ssid}")
    subprocess.run(["netsh", "wlan", "disconnect"],
                   capture_output=True, timeout=10, creationflags=config.NO_WINDOW)
    time.sleep(1)
    _import_wifi_profile(ssid)

    result = subprocess.run(
        ["netsh", "wlan", "connect", f"name={ssid}"],
        capture_output=True, text=True, timeout=15,
        encoding="utf-8", errors="replace",
        creationflags=config.NO_WINDOW,
    )
    if result.returncode == 0:
        time.sleep(6)
        return True

    # 直连失败 → 用密码创建 WPA 配置文件后重试
    if password:
        xml = WPA_PROFILE_XML.format(ssid=ssid, password=password)
        xml_path = os.path.join(SCRIPT_DIR, f"_tmp_{ssid}.xml")
        try:
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(xml)
            subprocess.run(
                ["netsh", "wlan", "add", "profile", f"filename={xml_path}", "user=all"],
                capture_output=True, timeout=10, creationflags=config.NO_WINDOW,
            )
            result = subprocess.run(
                ["netsh", "wlan", "connect", f"name={ssid}"],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace",
                creationflags=config.NO_WINDOW,
            )
            if result.returncode == 0:
                time.sleep(6)
                return True
        finally:
            if os.path.exists(xml_path):
                os.remove(xml_path)

    log.error(f"连接 {ssid} 失败")
    return False


WPA_PROFILE_XML = """<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
    <name>{ssid}</name>
    <SSIDConfig>
        <SSID>
            <name>{ssid}</name>
        </SSID>
    </SSIDConfig>
    <connectionType>ESS</connectionType>
    <connectionMode>auto</connectionMode>
    <MSM>
        <security>
            <authEncryption>
                <authentication>WPA2PSK</authentication>
                <encryption>AES</encryption>
                <useOneX>false</useOneX>
            </authEncryption>
            <sharedKey>
                <keyType>passPhrase</keyType>
                <protected>false</protected>
                <keyMaterial>{password}</keyMaterial>
            </sharedKey>
        </security>
    </MSM>
</WLANProfile>"""


# ============================================================
# API 登录（portal 类型）
# ============================================================
def api_login(network: dict) -> bool:
    payload = {
        "domain": network.get("domain", "default"),
        "username": network["username"],
        "password": network["password"],
    }
    base = network["portal_base"]
    try:
        r = requests.post(
            f"{base}/api/portal/v1/login",
            json=payload, timeout=10,
        )
        if not r.text:
            log.error("Portal API 空响应")
            return False
        resp = r.json()
        if resp.get("reply_code") == 0:
            log.info(f"{network['ssid']} 登录成功")
            return True
        msg = resp.get("results", {}).get("io_reply_msg", str(resp))
        log.warning(f"{network['ssid']} 登录失败: {msg}")
        return False
    except requests.RequestException as e:
        log.error(f"Portal 请求异常: {e}")
        return False
    except ValueError:
        log.error("Portal 返回非 JSON")
        return False


# ============================================================
# 主循环
# ============================================================
def main():
    # 安全延迟 — 等系统启动稳定
    log.info("预登录守护启动，等待系统稳定 (15s)...")
    time.sleep(15)

    cfg = config.load_config()
    interval = cfg.get("check_interval", 10)
    networks = cfg.get("networks", [])

    log.info("=" * 50)
    log.info(f"NJUST 预登录守护 (API 模式)")
    log.info(f"已配置 {len(networks)} 个网络")
    log.info(f"自启状态: {cfg.get('autostart', False)}")
    log.info("=" * 50)

    was_online = True
    cooldown = 0
    fail_streak = 0

    while True:
        try:
            # 自启开关 — 关闭则休眠
            if not config.load_config().get("autostart", False):
                time.sleep(10)
                continue

            online = check_internet()
            if online:
                if not was_online:
                    log.info("网络恢复")
                was_online = True
                fail_streak = 0
                cooldown = max(0, cooldown - 1)
                time.sleep(interval)
                continue

            # --- 断网 ---
            if was_online:
                log.warning(f"[{datetime.now():%H:%M:%S}] 网络断开")
                was_online = False
                cooldown = 0

            if cooldown > 0:
                cooldown -= 1
                time.sleep(interval)
                continue

            # 严重失败退避
            if fail_streak >= 5:
                log.error(f"连续失败 {fail_streak} 次，休眠 5 分钟")
                time.sleep(300)
                fail_streak = 0
                continue

            ssid = config.get_current_ssid()
            network = config.find_network(ssid) if ssid else None

            if not network:
                # WiFi 断了 → 尝试连接配置中的网络
                log.info("无 WiFi 连接，尝试连接配置中的网络...")
                for net in config.get_networks():
                    pwd = net.get("password", "") if net.get("type") == "wpa" else ""
                    if connect_wifi(net["ssid"], pwd):
                        ssid = net["ssid"]
                        network = net
                        break
                if not network:
                    cooldown = 6
                    time.sleep(interval)
                    continue

            ntype = network.get("type", "portal")
            log.info(f"当前 WiFi: {ssid} (type={ntype})，尝试恢复...")

            if ntype == "wpa":
                if connect_wifi(ssid, network.get("password", "")):
                    if check_internet():
                        log.info(f"{ssid} 连接成功，网络已通")
                        cooldown = 6
                    else:
                        fail_streak += 1
                        cooldown = 3
                else:
                    fail_streak += 1
                    cooldown = 3

            elif ntype == "portal":
                portal_ok = portal_reachable(network["portal_base"])
                if not portal_ok:
                    log.warning("Portal 不可达，重连 WiFi...")
                    if not connect_wifi(ssid):
                        fail_streak += 1
                        cooldown = 3
                        time.sleep(interval)
                        continue
                    if not portal_reachable(network["portal_base"]):
                        fail_streak += 1
                        cooldown = 3
                        time.sleep(interval)
                        continue

                if api_login(network):
                    fail_streak = 0
                    cooldown = 6
                else:
                    fail_streak += 1
                    cooldown = 3

        except Exception as e:
            log.error(f"异常: {e}")
            time.sleep(interval)

        time.sleep(interval)


if __name__ == "__main__":
    main()
