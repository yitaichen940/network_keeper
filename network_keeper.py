#!/usr/bin/env python3
"""
浏览器登录工具 — 用 Playwright 模拟人工登录校园网认证页面。
供 network_tray.py 调用，不单独运行。
"""

import os
import sys
import time

from playwright.sync_api import sync_playwright

import config

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(SCRIPT_DIR, "network_keeper.log")
PROFILE_DIR = os.path.join(SCRIPT_DIR, "browser_profile")
log = config.setup_logging("Browser", LOG_FILE, console=False)


def browser_login(network: dict | None = None) -> bool:
    """
    用 Playwright 打开 portal 认证页面，填表登录。
    network: config.json 中 network 条目，type 须为 "portal"
    """
    if network is None:
        networks = config.get_networks()
        network = next((n for n in networks if n.get("type") == "portal"), None)
    if network is None:
        log.error("browser_login: 未找到 portal 网络配置")
        return False

    ssid = network.get("ssid", "")
    portal_base = network.get("portal_base", "")
    portal_url = f"{portal_base}/portal/index.html"
    username = network.get("username", "")
    password = network.get("password", "")
    domain = network.get("domain", "default")
    headless = config.headless()
    browser_name = config.browser()

    log.info(f"启动浏览器 ({browser_name})...")

    try:
        playwright = sync_playwright().start()
        os.makedirs(PROFILE_DIR, exist_ok=True)

        context = playwright.chromium.launch_persistent_context(
            user_data_dir=PROFILE_DIR,
            headless=headless,
            channel=browser_name,
            args=["--disable-blink-features=AutomationControlled", "--disable-gpu"],
            ignore_https_errors=True,
        )
        page = context.new_page()

        try:
            log.info(f"打开认证页面: {portal_url}")
            page.goto(portal_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(3000)

            login_visible = page.locator("#loginBtn").is_visible()
            if not login_visible:
                page.wait_for_timeout(2000)
                login_visible = page.locator("#loginBtn").is_visible()

            if not login_visible:
                log.info("登录表单未出现（可能已在线）")
                return True

            username_field = page.locator("#username")
            password_field = page.locator("#password")
            username_field.wait_for(state="visible", timeout=5000)

            current_user = username_field.input_value() or ""
            current_pass = password_field.input_value() or ""

            if not current_user:
                log.info("填入用户名...")
                username_field.fill(username)
                time.sleep(0.2)
            else:
                log.info("用户名已自动填充")

            if not current_pass:
                log.info("填入密码...")
                password_field.fill(password)
                time.sleep(0.2)
            else:
                log.info("密码已自动填充")

            try:
                domain_sel = page.locator("#domain")
                if domain_sel.is_visible():
                    domain_sel.select_option(domain)
            except Exception:
                pass

            log.info("点击登录...")
            page.locator("#loginBtn").click()
            page.wait_for_timeout(8000)
            time.sleep(2)

            log.info(f"{ssid} 浏览器登录完成")
            return True

        except Exception as e:
            log.error(f"浏览器操作异常: {e}")
            return False
        finally:
            context.close()
            playwright.stop()

    except Exception as e:
        log.error(f"浏览器启动失败: {e}")
        return False


# ============================================================
# 独立运行（调试用）
# ============================================================
if __name__ == "__main__":
    print("测试浏览器登录...")
    result = browser_login()
    print("结果:", "成功" if result else "失败")
