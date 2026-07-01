#!/usr/bin/env python3
"""共享配置中心 — 所有脚本从这里读取配置"""

import ctypes
import json
import logging
import os
import re
import subprocess
import sys
import winreg
from logging.handlers import RotatingFileHandler

# 禁止 subprocess 弹出控制台窗口
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
TASK_NAME = "NJUST Network PreLogin"

# 日志轮转配置
LOG_MAX_BYTES = 120 * 1024   # 单文件 120KB
LOG_BACKUP_COUNT = 2         # 保留 2 个历史文件


# ============================================================
# 配置读写
# ============================================================
def load_config() -> dict:
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def get_networks() -> list[dict]:
    return load_config().get("networks", [])


def find_network(ssid: str) -> dict | None:
    """根据 WiFi SSID 找到匹配的网络配置"""
    if not ssid:
        return None
    for net in get_networks():
        if net.get("ssid", "").strip().lower() == ssid.strip().lower():
            return net
    return None


# ============================================================
# WiFi 检测
# ============================================================
def get_current_ssid() -> str | None:
    """通过 netsh 获取当前连接的 WiFi 名称"""
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True, text=True, timeout=5,
            encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW,
        )
        for line in result.stdout.split("\n"):
            m = re.search(r"SSID\s*:\s*(.+)", line, re.IGNORECASE)
            if m:
                name = m.group(1).strip()
                return name if name else None
    except Exception:
        pass
    return None


# ============================================================
# 开机自启开关（通过 Windows 计划任务）
# ============================================================
def is_autostart_enabled() -> bool:
    """检查 config.json 中的自启开关"""
    return load_config().get("autostart", False)


def set_autostart(enable: bool):
    """写入 config.json 中的自启开关"""
    cfg = load_config()
    cfg["autostart"] = enable
    save_config(cfg)


# ============================================================
# 便捷属性
# ============================================================
def interval() -> int:
    return load_config().get("check_interval", 10)


def browser() -> str:
    return load_config().get("browser", "msedge")


def headless() -> bool:
    return load_config().get("headless", True)


# ============================================================
# 系统代理开关（配合 Clash Verge）
# ============================================================
_INET_KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
_saved_proxy_enabled = None
_saved_proxy_server = None


def proxy_off() -> bool:
    """关闭系统代理。返回 True 表示确实关了，False 表示本来就没开"""
    global _saved_proxy_enabled, _saved_proxy_server
    _saved_proxy_enabled = None  # 重置
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _INET_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE)
        _saved_proxy_enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
        if _saved_proxy_enabled == 0:
            winreg.CloseKey(key)
            _saved_proxy_enabled = None  # 标记：本来就没开，不需要恢复
            return False
        try:
            _saved_proxy_server, _ = winreg.QueryValueEx(key, "ProxyServer")
        except OSError:
            _saved_proxy_server = ""
        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
        winreg.CloseKey(key)
        _refresh_proxy()
        return True
    except Exception:
        _saved_proxy_enabled = None
        return False


def proxy_on():
    """恢复之前保存的系统代理（仅当 proxy_off 确实关过时）"""
    global _saved_proxy_enabled, _saved_proxy_server
    if _saved_proxy_enabled is None or _saved_proxy_enabled == 0:
        return
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _INET_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, _saved_proxy_enabled)
        if _saved_proxy_server:
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, _saved_proxy_server)
        winreg.CloseKey(key)
        _refresh_proxy()
    except Exception:
        pass


def _refresh_proxy():
    """通知 Windows 代理设置已变更"""
    ctypes.windll.wininet.InternetSetOptionW(0, 39, 0, 0)   # INTERNET_OPTION_SETTINGS_CHANGED
    ctypes.windll.wininet.InternetSetOptionW(0, 37, 0, 0)   # INTERNET_OPTION_REFRESH


# ============================================================
# 统一日志（轮转 + 详细格式）
# ============================================================
def setup_logging(name: str, log_file: str, console: bool = False) -> logging.Logger:
    """
    创建轮转日志 Logger。
    - 单文件最大 512KB，保留 2 个备份
    - 格式：时间 [级别] 模块:行号 消息
    """
    os.makedirs(os.path.dirname(log_file) or SCRIPT_DIR, exist_ok=True)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s:%(lineno)d %(message)s",
        datefmt="%m-%d %H:%M:%S",
    )

    handler = RotatingFileHandler(
        log_file, encoding="utf-8",
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
    )
    handler.setFormatter(fmt)

    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.addHandler(handler)

    if console:
        ch = logging.StreamHandler()
        ch.setFormatter(fmt)
        logger.addHandler(ch)

    return logger
