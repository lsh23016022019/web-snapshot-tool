"""WebSnapshotTool 入口：启动 PyQt5 主窗口。

支持命令行参数：
    --selftest   静默自测模式：不显示 GUI，对示例网址执行一次截图并退出
                 （用于验证打包后 Playwright 浏览器路径是否可用）
"""

import os
import sys

# 允许以任意工作目录运行（双击 / 快捷方式均可）；
# src 加入路径后，模块内可直接 import database / excel_handler 等
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication

from src.main_window import MainWindow
from src.qt_compat import apply_qt_workaround
from src.screenshot_engine import take_screenshot


def _setup_playwright_path():
    """决定 Playwright 浏览器搜索路径（打包浏览器兜底逻辑）。

    优先级：
    1) 打包后优先用内置浏览器：sys._MEIPASS/_pw_browsers（由 build.py 收集）
    2) 若内置目录缺失，回退到系统默认目录
       （AppData\\Local\\ms-playwright，英文路径，规避中文路径 ICU 崩溃）
    源码模式不设置，由 Playwright 自行使用系统默认目录。
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = os.path.join(sys._MEIPASS, "_pw_browsers")
        if os.path.isdir(bundled):
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = bundled
            return

    # 兜底：使用系统默认安装目录（需确保已 playwright install chromium）
    default_pw = os.path.join(
        os.path.expanduser("~"), "AppData", "Local", "ms-playwright")
    if os.path.isdir(default_pw):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = default_pw


def _selftest():
    """命令行自测：对示例网址截图一次，验证打包后浏览器可用。"""
    save_dir = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "screenshots", "_selftest")
    print("[selftest] 保存目录:", save_dir)
    path, ok, msg = take_screenshot(
        "自测-百度", "https://www.baidu.com", save_dir, height=600, wait_seconds=3)
    if ok:
        print("[selftest] 截图成功:", path)
        print("SELFTEST_OK")
    else:
        print("[selftest] 截图失败:", msg)
        print("SELFTEST_FAIL")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        _setup_playwright_path()
        sys.exit(_selftest())

    _setup_playwright_path()
    apply_qt_workaround()  # 必须先于 QApplication：修复中文路径下的 Qt 插件加载
    app = QApplication(sys.argv)
    # 设置应用图标（托盘与主窗口共用）
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    window = MainWindow()
    window.show()
    window.log("程序已启动")
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
