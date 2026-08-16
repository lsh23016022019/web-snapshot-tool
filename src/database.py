"""SQLite 数据库模块：管理 websites 表的基础增删改查。"""

import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

# 数据库文件存放目录：优先以可执行文件所在目录为基准，避免打包后
# __file__ 落在 _MEIPASS 临时目录导致数据库随临时目录被清理（重启即"丢失"）
if getattr(sys, "frozen", False):
    _BASE = Path(sys.executable).resolve().parent
else:
    _BASE = Path(__file__).resolve().parent.parent
DATA_DIR = _BASE / "data"
DB_PATH = DATA_DIR / "websites.db"


@contextmanager
def _get_conn():
    """获取数据库连接（退出时自动提交并关闭）。"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """初始化数据库：创建 websites 表（若不存在）。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS websites (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT    NOT NULL,           -- 网站名
                url         TEXT    NOT NULL,           -- 网址
                enabled     INTEGER NOT NULL DEFAULT 1, -- 是否参与定时截图
                last_time   TEXT,                       -- 上次截图时间
                last_status TEXT                        -- 上次截图状态
            )
            """
        )


def add_website(name, url, enabled=1):
    """添加网站，返回新记录的 id。"""
    with _get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO websites (name, url, enabled) VALUES (?, ?, ?)",
            (name, url, enabled),
        )
        return cur.lastrowid


def update_website(website_id, name=None, url=None):
    """按 id 更新网站名和/或网址。"""
    fields, values = [], []
    if name is not None:
        fields.append("name = ?")
        values.append(name)
    if url is not None:
        fields.append("url = ?")
        values.append(url)
    if not fields:
        return False
    values.append(website_id)
    with _get_conn() as conn:
        cur = conn.execute(
            f"UPDATE websites SET {', '.join(fields)} WHERE id = ?",
            values,
        )
        return cur.rowcount > 0


def delete_website(website_id):
    """按 id 删除网站，返回是否删除成功。"""
    with _get_conn() as conn:
        cur = conn.execute("DELETE FROM websites WHERE id = ?", (website_id,))
        return cur.rowcount > 0


def get_all_websites():
    """获取全部网站记录，返回字典列表（按 id 排序）。"""
    with _get_conn() as conn:
        rows = conn.execute("SELECT * FROM websites ORDER BY id").fetchall()
        return [dict(row) for row in rows]


def update_status(website_id, status, last_time=None):
    """更新网站的上次截图状态；last_time 缺省为当前时间。"""
    if last_time is None:
        last_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _get_conn() as conn:
        conn.execute(
            "UPDATE websites SET last_status = ?, last_time = ? WHERE id = ?",
            (status, last_time, website_id),
        )


# 模块导入时自动建库建表，保证表结构始终存在
init_db()
