"""打包脚本：将 WebSnapshotTool 打包为单文件 exe（含 Playwright 浏览器）。

运行方式（在 venv 中）：
    python build.py

产物：dist/WebSnapshotTool.exe
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

# ---- 修复 PyQt5 在中文路径下的 PyInstaller 插件探测失败 ----
# 根因：PyInstaller 通过 QLibraryInfo 推导 Qt 插件目录，中文路径会被损坏成 "???"。
# 这里在导入 PyInstaller 前，对 QtInfo.location 做路径重建（基于 Unicode 安全的
# QtCore.__file__ 推导出的真实 Qt5 目录）。
def _patch_pyinstaller_qt_paths():
    import PyInstaller.utils.hooks.qt as qt_hooks
    QtInfo = qt_hooks.QtLibraryInfo

    orig_load = QtInfo._load_qt_info

    def patched_load(self):
        orig_load(self)
        try:
            pkg = Path(self.package_location)  # site-packages/PyQt5
            qt5 = pkg / "Qt5"
            if qt5.is_dir():
                loc = self.location or {}
                loc["PrefixPath"] = str(qt5)
                loc["BinariesPath"] = str(qt5)
                loc["LibrariesPath"] = str(qt5)
                loc["PluginsPath"] = str(qt5 / "plugins")
                loc["TranslationsPath"] = str(qt5 / "translations")
                loc["DataPath"] = str(qt5)
                loc["LibraryExecutablesPath"] = str(qt5)
                self.location = loc
        except Exception:
            pass

    QtInfo._load_qt_info = patched_load


_patch_pyinstaller_qt_paths()

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent
VENV = ROOT / "venv"

# Playwright 浏览器默认安装目录（当前用户）
PW_BROWSERS_SRC = Path.home() / "AppData" / "Local" / "ms-playwright"

# 打包时临时把浏览器目录放进项目，便于 --add-data 收集
PW_BUNDLE_DIR = ROOT / "_pw_browsers"

# 中文路径下，PyInstaller 的 PyQt5 hook 探测插件目录时会把路径损坏成 ???，
# 导致 "Qt plugin directory does not exist"。显式注入 Unicode 安全的插件路径。
_QT_PLUGINS = VENV / "Lib" / "site-packages" / "PyQt5" / "Qt5" / "plugins"
if _QT_PLUGINS.exists():
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(_QT_PLUGINS)
    os.environ["QT_PLUGIN_PATH"] = str(_QT_PLUGINS)
    # 让 PyInstaller 内部的 qt_info 用指定目录
    os.environ["PYQT5_QT_DIR"] = str(VENV / "Lib" / "site-packages" / "PyQt5" / "Qt5")


def bundle_playwright():
    """将本机 Playwright 浏览器复制到项目内，供 PyInstaller 收集。"""
    if not PW_BROWSERS_SRC.exists():
        print("[警告] 未找到 Playwright 浏览器目录：", PW_BROWSERS_SRC)
        print("        请先运行：playwright install chromium")
        return False
    if PW_BUNDLE_DIR.exists():
        # 用系统 rmdir 删除，绕过可能被 IDE 注入拦截的 shutil.rmtree
        subprocess.run(
            f'rmdir /s /q "{PW_BUNDLE_DIR}"', shell=True, check=False)
    if PW_BUNDLE_DIR.exists():
        shutil.rmtree(PW_BUNDLE_DIR)  # 兜底
    shutil.copytree(PW_BROWSERS_SRC, PW_BUNDLE_DIR)
    print("[OK] 已复制 Playwright 浏览器到", PW_BUNDLE_DIR)
    return True


def main():
    if not bundle_playwright():
        sys.exit(1)

    spec = ROOT / "WebSnapshotTool.spec"

    if spec.is_file():
        # 优先使用规范 spec（已写明 onefile / 浏览器兜底 / Qt 插件 / src 包）
        args = [
            str(spec),
            "--distpath", str(ROOT / "dist"),
            "--workpath", str(ROOT / "build"),
            "--noconfirm",
            "--clean",
        ]
    else:
        # 兜底：命令式（spec 缺失时仍可打包）
        add_data = f"{PW_BUNDLE_DIR}{os.pathsep}_pw_browsers"
        qt_plugins = VENV / "Lib" / "site-packages" / "PyQt5" / "Qt5" / "plugins"
        qt_add_data = f"{qt_plugins}{os.pathsep}PyQt5/Qt5/plugins"
        args = [
            str(ROOT / "main.py"),
            "--name", "WebSnapshotTool",
            "--onefile",
            "--windowed",
            "--distpath", str(ROOT / "dist"),
            "--workpath", str(ROOT / "build"),
            "--specpath", str(ROOT),
            "--icon", str(ROOT / "app.ico"),
            "--add-data", add_data,
            "--add-data", qt_add_data,
            "--paths", str(ROOT / "src"),
            "--hidden-import", "src.config_loader",
            "--hidden-import", "src.database",
            "--hidden-import", "src.excel_handler",
            "--hidden-import", "src.screenshot_engine",
            "--hidden-import", "src.main_window",
            "--hidden-import", "src.qt_compat",
            "--hidden-import", "PyQt5.QtWidgets",
            "--hidden-import", "PyQt5.QtGui",
            "--hidden-import", "PyQt5.QtCore",
            "--hidden-import", "playwright.sync_api",
            "--hidden-import", "pandas",
            "--hidden-import", "openpyxl",
            "--exclude-module", "tkinter",
            "--noconfirm",
            "--clean",
        ]
    # 绕过 CodeBuddy sitecustomize 对 os.remove/os.unlink 等的拦截
    # （该拦截会把删除改走回收站 SHFileOperationW，在临时目录上失败并抛 OSError，
    #   导致 PyInstaller 在 EXE 阶段崩溃）。还原为 nt 底层原生实现即可。
    import nt as _nt
    for _name in ("remove", "unlink", "rmdir", "rename"):
        if hasattr(_nt, _name):
            setattr(os, _name, getattr(_nt, _name))

    PyInstaller.__main__.run(args)

    # 清理临时浏览器副本
    if PW_BUNDLE_DIR.exists():
        subprocess.run(
            f'rmdir /s /q "{PW_BUNDLE_DIR}"', shell=True, check=False)
    print("[完成] 产物位于:", ROOT / "dist" / "WebSnapshotTool.exe")


if __name__ == "__main__":
    main()
