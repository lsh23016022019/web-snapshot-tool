"""Qt 中文路径兼容补丁。

Qt 5.15 从 DLL 所在路径推导插件目录时，若路径含非 ASCII 字符（如中文），
会把字符损坏成 ???，导致启动时报错：
    qt.qpa.plugin: Could not find the Qt platform plugin in ""
    This application failed to start because no Qt platform plugin could be initialized.

必须在创建 QApplication 之前调用 apply_qt_workaround()（main.py 已接入）。
"""

import os
import sys

from PyQt5.QtCore import QCoreApplication


def apply_qt_workaround():
    """修复 Qt 插件搜索路径，并清理可能干扰平台插件选择的 DISPLAY 变量。

    兼容两种运行形态：
    - 源码模式：从 venv/site-packages/PyQt5/Qt5/plugins 加载插件
    - 单文件 exe 模式：从 sys._MEIPASS/PyQt5/Qt5/plugins 加载插件
    """
    if sys.platform != "win32":
        return

    # X-CMD / MSYS 等环境可能遗留 DISPLAY（如 needs-to-be-defined），
    # 会让 Windows 版 Qt 误判存在 X11 服务器，转而加载不存在的 xcb 插件
    os.environ.pop("DISPLAY", None)

    # 候选插件目录（按优先级）
    candidates = []

    # 1) 单文件打包后：PyInstaller 把 PyQt5 解压到 sys._MEIPASS
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, "PyQt5", "Qt5", "plugins"))
        candidates.append(os.path.join(sys._MEIPASS, "PyQt5", "plugins"))
        candidates.append(os.path.join(sys._MEIPASS, "plugins"))

    # 2) 源码模式：从 PyQt5 包安装位置推导
    import PyQt5

    candidates.append(os.path.join(os.path.dirname(PyQt5.__file__), "Qt5", "plugins"))

    # 3) 系统全局 Qt 安装兜底（极少数情况）
    candidates.append(r"C:\Qt\5.15.x\msvc2019_64\plugins")

    # 选择第一个真实存在的 plugins 目录
    plugins_dir = None
    for d in candidates:
        platforms = os.path.join(d, "platforms")
        if os.path.isdir(platforms):
            plugins_dir = d
            break

    if plugins_dir:
        QCoreApplication.addLibraryPath(plugins_dir)
        os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = plugins_dir
        os.environ["QT_QPA_PLATFORM"] = "windows"
    else:
        # 如果连目录都找不到，打印到 stderr 便于排查
        sys.stderr.write("[qt_compat] 警告：未找到可用的 Qt plugins 目录\n")
