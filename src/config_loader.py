"""配置加载模块：读写 config.json，统一管理保存路径/定时频率/浏览器设置。

读取失败时回退到默认值；写入时保留其他已有字段。
"""

import json
import os
import sys
import threading
from pathlib import Path

# 项目根目录：优先以可执行文件所在目录为基准，避免打包后
# __file__ 落在 _MEIPASS 临时目录导致路径解析到临时位置、截图"消失"
if getattr(sys, "frozen", False):
    # 单文件打包：exe 所在目录（用户双击位置，稳定可寻）
    ROOT_DIR = Path(sys.executable).resolve().parent
else:
    # 源码模式：src 的上一级
    ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"

_lock = threading.Lock()

DEFAULT_CONFIG = {
    "browser": {
        "headless": True,
        "viewport": {"width": 1920, "height": 1080},
        "timeout": 30000,
    },
    "paths": {
        "data": "data",
        "screenshots": "screenshots",
        "logs": "logs",
    },
    "screenshot": {
        "height": 800,
        "wait_seconds": 3,
    },
    "timer": {
        "enabled": False,
        "interval_minutes": 30,
    },
    "save_dir": str(ROOT_DIR / "screenshots"),
}


def _deep_merge(base, override):
    """递归合并字典：override 中的值覆盖 base。"""
    result = dict(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config():
    """读取 config.json；文件缺失或非法时返回默认配置。"""
    if not CONFIG_PATH.exists():
        return dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
        return _deep_merge(DEFAULT_CONFIG, user_cfg)
    except (json.JSONDecodeError, OSError):
        return dict(DEFAULT_CONFIG)


def save_config(cfg):
    """将配置写回 config.json（原子化写入，避免半截文件）。"""
    with _lock:
        tmp_path = CONFIG_PATH.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, CONFIG_PATH)


# ---- 便捷读取函数 ----


def get_save_dir():
    return load_config().get("save_dir", str(ROOT_DIR / "screenshots"))


def set_save_dir(save_dir):
    cfg = load_config()
    cfg["save_dir"] = save_dir
    save_config(cfg)


def get_screenshot_height():
    return load_config().get("screenshot", {}).get("height", 800)


def get_wait_seconds():
    return load_config().get("screenshot", {}).get("wait_seconds", 3)


def get_timer_interval_minutes():
    return load_config().get("timer", {}).get("interval_minutes", 30)


def get_browser_headless():
    return load_config().get("browser", {}).get("headless", True)
