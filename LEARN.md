# 从校园网守护项目学多线程与系统编程

> 面向 C++ 就业方向的学习路径，以本项目为真实案例。

---

## 第一章：项目骨架——为什么需要多线程

### 1.1 单线程的问题

如果这个程序只有一个线程，会是这样的：

```
循环:
  检测网络 → 断网了？ → 连WiFi → 登录 → 等10秒 → 回到开头
```

但这样有个致命问题：**检测网络和显示托盘图标无法同时进行**。`icon.run()` 会阻塞整个程序等待用户点击菜单，网络检测就停了。

### 1.2 我们的三线程架构

```
┌──────────────────────────────────┐
│ 线程1: monitor_loop()  (daemon)  │ ← 后台死循环，检测断网并修复
│ 线程2: refresh()       (daemon)  │ ← 每2秒更新图标颜色和标题
│ 线程3: icon.run()      (主线程)  │ ← 阻塞，等待用户点击托盘菜单
└──────────────────────────────────┘
```

**关键代码** (`network_tray.py`):

```python
# 启动后台线程
monitor = threading.Thread(target=monitor_loop, daemon=True)
monitor.start()

# 刷新线程
threading.Thread(target=refresh, daemon=True).start()

# 主线程被托盘占用（阻塞）
icon.run()
```

### 1.3 为什么两个子线程设置 daemon=True

`daemon=True` 意味着：**主线程退出时，子线程自动被杀死**。

如果设为 `daemon=False`，用户点托盘菜单的"退出"后，`icon.stop()` 让主线程结束，但子线程还在跑，进程永远关不掉。

> **C++ 对应**：`std::thread::detach()` 类似 daemon 线程，但 C++ 的 detach 更危险——主线程结束后 detach 的线程如果还在访问已销毁的变量，直接未定义行为。C++ 推荐用 `std::jthread`（C++20）或自己管理 join。

---

## 第二章：线程间的数据共享——全局状态

### 2.1 为什么需要共享状态

三个线程需要读写同一份数据：

- **monitor 线程**：检测到断网 → 更新 `app.status = "offline"`
- **refresh 线程**：读取 `app.status` → 决定图标颜色
- **主线程**：用户点菜单 → 读取 `app.status` → 显示状态文本

### 2.2 我们的实现：线程安全的全局对象

```python
class AppState:
    def __init__(self):
        self.enabled = True       # 监控是否开启
        self.status = "online"    # 当前状态：online/offline/reconnecting/stopped
        self.last_change = ""     # 最后一次状态变化时间
        self.current_ssid = ""    # 当前连接的WiFi名

app = AppState()  # 全局单例，三个线程共享
```

> **C++ 对应**：在 C++ 中，多线程共享数据需要额外保护。Python 的 GIL（全局解释器锁）让简单属性赋值天然线程安全，但 C++ 没有 GIL。

### 2.3 C++ 版本怎么写

```cpp
#include <mutex>
#include <string>
#include <atomic>

class AppState {
public:
    std::atomic<bool> enabled{true};  // atomic: 无锁线程安全
    // 复杂类型用 mutex 保护
    void set_status(const std::string& s) {
        std::lock_guard<std::mutex> lock(mtx_);
        status_ = s;
    }
    std::string get_status() const {
        std::lock_guard<std::mutex> lock(mtx_);
        return status_;
    }
private:
    mutable std::mutex mtx_;
    std::string status_ = "online";
};
```

**关键点**：
- `std::atomic<bool>` — 简单的 true/false 不需要锁，硬件保证原子操作
- `std::mutex` + `std::lock_guard` — RAII 风格的锁，离开作用域自动解锁（类似 Python `with`）
- `mutable` — 允许在 const 方法里加锁（锁本身需要修改内部状态）

---

## 第三章：智能指针——内存自动管理

Python 程序员不需要想"这个对象什么时候释放"，因为有垃圾回收。C++ 没有，所以需要智能指针。

### 3.1 Python vs C++ 内存管理

```python
# Python：你不管，GC 会回收
def create():
    return AppState()  # 引用计数归零时自动释放

# C++ 原始指针（不推荐）
AppState* create() {
    return new AppState();  // 谁负责 delete？容易忘
}

// C++ 智能指针（推荐）
#include <memory>
std::unique_ptr<AppState> create() {
    return std::make_unique<AppState>();  // 离开作用域自动 delete
}
```

### 3.2 三种智能指针速查

| 类型 | 用途 | 类比 Python |
|------|------|-------------|
| `unique_ptr` | 独占所有权，不能拷贝 | 局部变量 |
| `shared_ptr` | 共享所有权，引用计数 | Python 对象（也是引用计数） |
| `weak_ptr` | 观察 shared_ptr，不增加计数 | `weakref.ref()` |

### 3.3 本项目对应：Playwright 的资源管理

我们的 `browser_login()` 函数：

```python
context = playwright.chromium.launch_persistent_context(...)
try:
    # 使用浏览器...
finally:
    context.close()   # 必须手动关闭
    playwright.stop()
```

C++ 的 RAII 版本：

```cpp
class BrowserSession {
public:
    BrowserSession() {
        // 启动浏览器（分配资源）
    }
    ~BrowserSession() {
        // 自动清理（类似 Python finally）
        context_.close();
        playwright_.stop();
    }
    // 禁止拷贝，防止双重释放
    BrowserSession(const BrowserSession&) = delete;
    BrowserSession& operator=(const BrowserSession&) = delete;
};
```

这就是 C++ 的核心思想：**资源获取即初始化（RAII）**——构造时申请，析构时释放，永远不会忘。

---

## 第四章：subprocess 与系统调用

### 4.1 subprocess 的线程安全

我们的监控线程每 10 秒调一次 `netsh wlan show interfaces`：

```python
result = subprocess.run(
    ["netsh", "wlan", "show", "interfaces"],
    capture_output=True, text=True, timeout=5,
    encoding="utf-8", errors="replace",
    creationflags=subprocess.CREATE_NO_WINDOW,  # 不弹黑框
)
```

`subprocess.run` 是线程安全的——它会 `fork+exec` 一个新进程，不会干扰其他线程。但 **超时控制很重要**：如果 netsh 卡住了，`timeout=5` 保证线程不会永久阻塞。

### 4.2 C++ 执行外部命令

```cpp
#include <cstdio>
#include <memory>
#include <array>

std::string exec(const char* cmd) {
    std::array<char, 128> buffer;
    std::string result;
    // popen: 打开管道读取命令输出
    std::unique_ptr<FILE, decltype(&_pclose)> pipe(
        _popen(cmd, "r"), _pclose
    );
    while (fgets(buffer.data(), buffer.size(), pipe.get()) != nullptr) {
        result += buffer.data();
    }
    return result;
}
// 使用：exec("netsh wlan show interfaces")
```

注意这里 `unique_ptr` 的第二个模板参数——传入自定义删除器 `_pclose`，确保管道文件句柄一定被关闭。

---

## 第五章：异常安全——不能让一个线程崩掉整个进程

### 5.1 监控线程的防护

```python
def monitor_loop():
    while True:
        try:
            online = check_internet()
            # ... 网络恢复逻辑 ...
        except Exception as e:
            log.error(f"异常: {e}")
            time.sleep(interval)  # 出错不退出，继续循环
        time.sleep(interval)
```

这个 `try/except` 包住了整个循环体。任何意外——requests 超时、JSON 解析失败、netsh 崩溃——都只会打印一条日志然后继续，不会让整个程序挂掉。

### 5.2 C++ 异常安全

```cpp
void monitor_loop() {
    while (running_) {
        try {
            bool online = check_internet();
            // ... 业务逻辑 ...
        } catch (const std::exception& e) {
            // log << e.what();
            std::this_thread::sleep_for(std::chrono::seconds(10));
        }
    }
}
```

C++ 中有个更隐蔽的问题：**如果一个线程抛出未捕获异常，整个进程直接 terminate**。不像 Python，线程崩了默认不会影响其他线程。

**关键规则**：每个 C++ 线程的顶层函数都要 try/catch 所有异常。

---

## 第六章：线程通信——优雅退出

### 6.1 我们的退出流程

```python
# 用户点击"退出"
def on_exit(icon, item):
    app.enabled = False   # 1. 告诉监控线程"别干活了"
    icon.stop()           # 2. 关闭托盘（主线程从 icon.run() 返回）
    os._exit(0)           # 3. 强制退出（daemon 线程自动死）
```

### 6.2 C++ 优雅退出

```cpp
class NetworkMonitor {
public:
    void start() {
        running_ = true;
        thread_ = std::jthread([this] { loop(); });
    }

    void stop() {
        running_ = false;        // 通知线程退出
        cv_.notify_all();        // 唤醒可能在 sleep 的线程
        // jthread 析构自动 join，等待线程结束
    }

private:
    std::atomic<bool> running_{false};
    std::jthread thread_;
    std::condition_variable cv_;  // 用于可中断的等待

    void loop() {
        while (running_) {
            // 用 condition_variable 替代 time.sleep()
            // 这样 stop() 后能立即响应，不用等 sleep 结束
            std::unique_lock lock(mtx_);
            cv_.wait_for(lock, std::chrono::seconds(10),
                         [this] { return !running_; });
            if (!running_) break;
            check_network();
        }
    }
};
```

**核心区别**：
- Python: `time.sleep(10)` 期间无法立即响应 `app.enabled = False`，必须等 sleep 结束
- C++: `condition_variable::wait_for` 可以被 `notify_all()` 立即唤醒，实现零延迟退出

---

## 第七章：项目拆解——从 0 复刻的步骤

### 阶段 1：最小原型（30 行）
```python
while True:
    if not has_internet():
        requests.post("http://m.njust.edu.cn/api/portal/v1/login", json={...})
    time.sleep(10)
```

### 阶段 2：加 WiFi 管理
- `netsh wlan show interfaces` 检测当前 SSID
- `netsh wlan connect` 切换网络
- 用 `subprocess.CREATE_NO_WINDOW` 隐藏黑框

### 阶段 3：加托盘 GUI
- pystray 创建图标
- 监控线程 + 刷新线程 + 主线程分离

### 阶段 4：加配置系统
- config.json 存多网络
- 支持 portal 和 wpa 两种类型

### 阶段 5：加预登录服务
- 计划任务 `/sc onstart /ru SYSTEM`
- 导出 WiFi 配置给 SYSTEM 账户
- 纯 API 模式（预登录时无桌面）

### 阶段 6：异常处理和日志
- 轮转日志
- 连续失败退避
- 所有 subprocess 加超时

---

## 第八章：C++ 面试高频考点（本项目相关）

| 考点 | 本项目对应 | 一句话答案 |
|------|-----------|-----------|
| 智能指针 | Playwright 资源的 RAII 管理 | `unique_ptr` 独占、`shared_ptr` 共享引用计数 |
| 线程安全 | `AppState` 多线程读写 | 简单类型用 `atomic`，复杂类型用 `mutex` |
| 死锁 | 多个 mutex 的加锁顺序 | 始终按相同顺序加锁，或用 `std::lock` 同时锁多个 |
| 条件变量 | 替代 `time.sleep` 的 `cv.wait_for` | 等待期间可被唤醒，实现优雅退出 |
| RAII | `BrowserSession` 自动清理 | 构造获取资源，析构释放，异常安全 |
| move 语义 | `unique_ptr` 不可拷贝只能移动 | 转移所有权，避免深拷贝，提高性能 |
| 线程 vs 进程 | `subprocess.run` 启动新进程 | 线程共享内存，进程独立地址空间 |

---

## 附录：本项目关键代码路径

```
network_tray.py:144  monitor_loop()      — 监控线程入口
network_tray.py:234  refresh()           — 图标刷新线程
network_tray.py:200  on_toggle_autostart — 自启开关回调（线程：主/托盘UI）
config.py:53         get_current_ssid()  — subprocess 调用 netsh
config.py:132        setup_logging()     — 轮转日志（线程安全）
network_service.py   main()              — 预登录服务入口（独立进程）
```
