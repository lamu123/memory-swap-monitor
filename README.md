# 内存监视器 · Memory & Swap Monitor

一个运行在 Linux 桌面上的小窗口，用于查看物理内存和交换空间（Swap）的实时占用。展开卡片可以找出占用较高的应用，快速定位内存压力。

## 功能

| 项目 | 窗口显示 |
| --- | --- |
| 物理内存 | 已用量、总量、可用量和使用率 |
| Swap | 已用量、总量、剩余量和使用率 |
| 趋势图 | 两项使用率最近 60 秒的变化，每秒取样一次 |
| 应用明细 | 两张卡片分别提供可收起的占用列表，按用量从高到低排序。展开后每 4 秒刷新 |

## 安装与启动

程序使用 Python、GTK 4 和 Libadwaita。需要 Linux 图形会话、Python 3.9 或更新版本、GTK 4.14 或更新版本，以及 Libadwaita 1.4 或更新版本。已在 Ubuntu 26.04 的 GNOME Wayland 会话中实测。

在 Ubuntu 上安装依赖：

~~~bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
~~~

在 GitHub 仓库页面通过「Code」克隆仓库或下载 ZIP。进入源码目录后，可以直接打开窗口：

~~~bash
/usr/bin/python3 memory_monitor.py
~~~

也可以添加到当前用户的应用菜单：

~~~bash
/usr/bin/python3 install.py
~~~

安装后在应用菜单搜索 **内存监视器**。如果旧窗口仍在运行，关闭后再打开即可加载新版。程序和菜单入口都安装在当前用户的数据目录，通常是 `~/.local/share`。安装和运行程序本身都无需管理员权限。

## 如何读懂数据

- **物理内存已用量**为 `MemTotal - MemAvailable`。可回收缓存会计入可用内存。
- **Swap 已用量**为 `SwapTotal - SwapFree`，覆盖系统当前已启用的交换空间。
- **应用明细**统计当前账户的进程。它按可执行程序归并通常属于同一应用的进程，并尝试使用应用菜单里的名称。多个 Python 脚本等共享解释器的任务可能归在同一项。
- **明细中带 `≈` 的数值**含有回退估算。程序优先读取内核的 PSS 和 SwapPss，按比例分摊共享页。某些进程限制读取时，程序用 RSS 和 VmSwap 估算。
- **明细与系统总量采用不同口径**。系统总量还包含其他账户、服务、内核及缓存等开销，明细以当前账户可读取的数据为准。Swap 明细只列出用量大于零的应用。

总量取自 `/proc/meminfo`，进程明细取自 `/proc/<PID>/smaps_rollup` 和 `/proc/<PID>/status`。监视器在本地读取这些指标，历史只保留在当前窗口的内存里。

## 文件

| 文件 | 用途 |
| --- | --- |
| `memory_monitor.py` | 窗口、用量条、趋势图和刷新逻辑 |
| `app_usage.py` | 读取、归并和统计应用进程占用 |
| `install.py` | 安装程序文件和当前用户的应用菜单入口 |

## 卸载菜单版

关闭窗口，然后在用户数据目录中移除 `memory-swap-monitor` 文件夹和 `applications/local.xukeyin.MemorySwapMonitor.desktop` 文件。源码目录可以按需保留。
