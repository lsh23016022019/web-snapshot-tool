"""截图引擎：使用 Playwright 无头浏览器访问网页并截取页面顶部区域。"""

import os
import re
from datetime import datetime

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from src import config_loader as config

VIEWPORT_WIDTH = 1920     # 视口宽度（像素）
LOAD_TIMEOUT = 30_000     # 页面加载超时（毫秒）
EXTRA_WAIT = 3_000        # 加载完成后额外等待 3 秒，确保动态内容渲染


def take_screenshot(name, url, save_path, height=800, wait_seconds=3, retries=2,
                    should_abort=None):
    """打开网址并截取页面顶部 height 像素区域。

    :param name: 网站名（用于生成文件名）
    :param url: 目标网址
    :param save_path: 截图保存目录（不存在时自动创建）
    :param height: 截取页面顶部的高度（像素）
    :param wait_seconds: 加载完成后额外等待秒数（默认 3）
    :param retries: 失败自动重试次数（默认 2，即最多尝试 3 次）
    :param should_abort: 可选可调用对象，返回 True 时中止本次截图任务
    :return: (保存路径, 是否成功, 错误信息)；失败时保存路径为空字符串
    """
    os.makedirs(save_path, exist_ok=True)

    def _aborted():
        return callable(should_abort) and should_abort()

    last_err = ""
    for attempt in range(retries + 1):
        if _aborted():
            return "", False, "已中止"
        if attempt > 0:
            # 重试前短暂冷却，避免连续失败打满资源
            import time as _time
            for _ in range(20):   # 以 0.1s 为步长检查中止，避免冷却期间无法停止
                if _aborted():
                    return "", False, "已中止"
                _time.sleep(0.1)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=config.get_browser_headless())
                try:
                    # 视口高度设为截取高度，保证 clip 区域有效
                    page = browser.new_page(
                        viewport={"width": VIEWPORT_WIDTH, "height": height}
                    )
                    page.goto(url, wait_until="domcontentloaded", timeout=LOAD_TIMEOUT)
                    page.wait_for_load_state("load", timeout=LOAD_TIMEOUT)
                    # 兜底：强制滚动到绝对顶部，确保截取的是页面顶端
                    try:
                        page.evaluate("window.scrollTo(0, 0)")
                    except Exception:
                        pass
                    page.wait_for_timeout(int(wait_seconds * 1000))  # 额外等待
                    page.screenshot(
                        path=_build_path(name, save_path),
                        clip={"x": 0, "y": 0, "width": VIEWPORT_WIDTH, "height": height},
                    )
                finally:
                    browser.close()
            return _build_path(name, save_path), True, ""
        except (PlaywrightTimeoutError, TimeoutError) as e:
            last_err = f"页面加载超时: {e}"
        except PlaywrightError as e:
            # 包含 DNS 解析失败（net::ERR_NAME_NOT_RESOLVED）等网络错误
            last_err = f"网络或浏览器错误: {e}"
        except Exception as e:
            last_err = f"未知错误: {e}"
        # 仅当还有重试次数时继续
        if attempt < retries:
            continue
    return "", False, last_err


def _build_path(name, save_path):
    """根据网站名与保存目录生成 {name}_{年月日_时分秒}.png 完整路径。"""
    safe_name = re.sub(r'[\\/:*?"<>|]', "_", name)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(save_path, f"{safe_name}_{timestamp}.png")
