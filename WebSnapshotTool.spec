# -*- mode: python ; coding: utf-8 -*-
# =============================================================================
# WebSnapshotTool 打包规范 (PyInstaller spec)
# -----------------------------------------------------------------------------
# 本 spec 由 build.py 在打包前自动生成/刷新，也可单独使用：
#     pyinstaller WebSnapshotTool.spec
# 生成产物：dist/WebSnapshotTool.exe （单文件、无控制台窗口）
#
# 关键设计：
#  - onefile：所有依赖（含 Playwright 浏览器）压进单个 exe，运行时解压到
#    sys._MEIPASS 临时目录；main.py 的 _setup_playwright_path() 据此定位浏览器。
#  - 浏览器兜底：datas 收集 _pw_browsers（由 build.py 从
#    %LOCALAPPDATA%/ms-playwright 复制），缺失时 exe 回退系统默认目录。
#  - Qt 插件：显式收集 PyQt5/Qt5/plugins，规避中文路径下 PyInstaller 探测失败。
#  - src 包：通过 pathex + hiddenimports 确保 src.* 模块被收集（修复
#    ModuleNotFoundError: config_loader）。
# =============================================================================
import os

# SPECPATH 由 PyInstaller 注入，指向本 spec 所在目录（项目根）
ROOT = SPECPATH
SRC = os.path.join(ROOT, "src")
PW_BUNDLE = os.path.join(ROOT, "_pw_browsers")
QT_PLUGINS = os.path.join(
    ROOT, "venv", "Lib", "site-packages", "PyQt5", "Qt5", "plugins")

datas = []
if os.path.isdir(PW_BUNDLE):
    datas.append((PW_BUNDLE, "_pw_browsers"))
if os.path.isdir(QT_PLUGINS):
    datas.append((QT_PLUGINS, "PyQt5/Qt5/plugins"))

hiddenimports = [
    "src.config_loader",
    "src.database",
    "src.excel_handler",
    "src.screenshot_engine",
    "src.main_window",
    "src.qt_compat",
    "PyQt5.QtWidgets",
    "PyQt5.QtGui",
    "PyQt5.QtCore",
    "playwright.sync_api",
    "pandas",
    "openpyxl",
]

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[SRC],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="WebSnapshotTool",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(ROOT, "app.ico")],
)
