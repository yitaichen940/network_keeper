# 校园网守护

Windows 系统托盘程序，断网时自动重连。支持 Portal 认证（校园网）和 WPA 密码（家庭 WiFi）。

## 快速开始

```bash
pip install playwright pystray Pillow requests
```

1. 复制 `config.example.json` 为 `config.json`，填入你的网络信息
2. 双击 `启动网络守护.vbs`（或 `启动网络守护.bat`）
3. 右下角托盘出现绿色圆点，右击可操作

## 配置

```json
{
  "autostart": false,
  "check_interval": 10,
  "browser": "msedge",
  "headless": true,
  "networks": [
    {
      "ssid": "CampusWiFi",
      "type": "portal",
      "portal_base": "http://portal.example.edu.cn",
      "username": "学号",
      "password": "密码",
      "domain": "default"
    },
    {
      "ssid": "HomeWiFi",
      "type": "wpa",
      "password": "WiFi密码"
    }
  ]
}
```

- `type: "portal"` — 开放 WiFi + Web 认证
- `type: "wpa"` — 密码 WiFi，直连上网

## 托盘菜单

- **当前网络 — 状态** — 显示 SSID 和连接状态
- **开机自启** — 是否在登录前自动连网
- **停止/启动监控** — 临时暂停
- **退出** — 关闭程序

图标：🟢在线 🟡重连中 🔴断开 ⚫已暂停

## 文件

| 文件 | 用途 |
|------|------|
| `network_tray.py` | 托盘主程序 |
| `network_service.py` | 预登录守护 |
| `network_keeper.py` | 浏览器登录（兜底） |
| `config.py` | 配置 + 日志轮转 |
| `config.json` | 网络凭据（gitignore） |
| `config.example.json` | 配置模板 |
| `install_service.bat` | 安装开机自启（管理员运行） |
| `启动网络守护.vbs` | 无窗口启动 |
| `停止网络守护.bat` | 停止进程 |

## 安全

- 所有凭据仅存于 `config.json`，已加入 `.gitignore`
- Python 源码中无任何硬编码密码
- 日志自动轮转，120KB×3，不含敏感信息

## 日志

`network_keeper.log` — 托盘 + 浏览器操作日志

格式：`月-日 时:分:秒 [级别] 模块:行号 消息`
