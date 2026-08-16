"""Excel 处理模块：读取网站导入表、生成导入模板。"""

from pathlib import Path

import pandas as pd

# 列名别名（统一小写比较），用于自动识别表头
NAME_ALIASES = {"网站名", "网站名称", "名称", "name"}
URL_ALIASES = {"网址", "链接", "链接地址", "url"}

TEMPLATE_NAME = "导入模板.xlsx"


def _desktop_dir():
    """返回桌面目录（兼容 OneDrive 桌面重定向）。"""
    home = Path.home()
    for candidate in (home / "Desktop", home / "OneDrive" / "Desktop"):
        if candidate.is_dir():
            return candidate
    desktop = home / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    return desktop


def read_excel(file_path):
    """读取 .xlsx/.xls 网站导入表，返回 [(网站名, 网址), ...] 列表。

    自动识别'网站名'和'网址'列（支持常见别名）；
    列缺失、文件为空或无法解析时抛出带清晰提示的 ValueError。
    """
    try:
        df = pd.read_excel(file_path)
    except ImportError as e:
        suffix = Path(file_path).suffix
        raise ValueError(
            f"缺少读取 {suffix} 文件所需的库（.xls 需安装 xlrd），请改用 .xlsx 文件。原始错误：{e}"
        )
    except Exception as e:
        raise ValueError(f"读取 Excel 文件失败（仅支持 .xlsx/.xls）：{e}")

    if df.empty:
        raise ValueError("Excel 文件为空，没有可导入的数据")

    # 自动识别表头：按列名别名匹配
    name_col = url_col = None
    for col in df.columns:
        key = str(col).strip().lower()
        if name_col is None and key in NAME_ALIASES:
            name_col = col
        if url_col is None and key in URL_ALIASES:
            url_col = col

    if name_col is None:
        raise ValueError("未找到'网站名'列：请使用标准模板（含'网站名'、'网址'两列）")
    if url_col is None:
        raise ValueError("未找到'网址'列：请使用标准模板（含'网站名'、'网址'两列）")

    rows = []
    for _, row in df.iterrows():
        name = "" if pd.isna(row[name_col]) else str(row[name_col]).strip()
        url = "" if pd.isna(row[url_col]) else str(row[url_col]).strip()
        if name and url:
            rows.append((name, url))
    if not rows:
        raise ValueError("Excel 中没有有效的数据行（网站名和网址均不能为空）")
    return rows


def generate_template():
    """在桌面生成标准的 导入模板.xlsx（含表头和示例数据），返回文件完整路径。"""
    df = pd.DataFrame(
        {
            "网站名": ["示例-百度", "示例-哔哩哔哩", "示例-知乎"],
            "网址": [
                "https://www.baidu.com",
                "https://www.bilibili.com",
                "https://www.zhihu.com",
            ],
        }
    )
    save_path = _desktop_dir() / TEMPLATE_NAME
    with pd.ExcelWriter(save_path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)
        # 顺手调整列宽，让模板更美观
        sheet = writer.sheets["Sheet1"]
        sheet.column_dimensions["A"].width = 24
        sheet.column_dimensions["B"].width = 40
    return str(save_path)
