#!/usr/bin/env python3
"""共享配置中心 — 所有脚本从这里读取配置"""

import json
import logging
import os
import re
import subprocess
import sys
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
