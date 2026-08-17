"""主窗口：WebSnapshotTool 图形界面框架。"""

import os
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtCore import QObject
from PyQt5.QtGui import QColor, QTextCursor, QIcon
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QAction,
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src import config_loader
from src import database
from src import excel_handler
from src.database import update_website
from src.screenshot_engine import take_screenshot

# 默认截图保存目录：项目根目录下的 screenshots/
DEFAULT_SAVE_DIR = config_loader.get_save_dir()

# 表格列名
TABLE_HEADERS = ["复选框", "序号", "网站名", "网址", "上次截图时间", "状态"]

# 状态文字对应的显示颜色
STATUS_COLORS = {"成功": "#2E7D32", "失败": "#C62828", "等待": "#9E9E9E"}

# 失败自动重试次数（截图引擎内部使用）
SNAPSHOT_RETRIES = 2


class MainWindow(QMainWindow):
    """WebSnapshotTool 主窗口。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("WebSnapshotTool — 网站定时截图工具")
        self.resize(1100, 800)
        self.setMinimumSize(900, 600)
        # 截图工作线程（避免阻塞 UI）
        self._worker = None
        self._snapshot_thread = None
        self._paused = False   # 当前是否处于暂停状态（用于切换按钮文字）
        self._init_ui()
        # 系统托盘（最小化到托盘而非退出）
        self._init_tray()
        # 初始化定时器（默认关闭，需用户手动开启）
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_timer_triggered)
        # 程序启动时自动加载数据库中的历史数据
        self.log(f"已加载 {self.refresh_table()} 条网站记录")
        self.log(f"保存路径：{self.edit_save_path.text()}")

    # ---------- 系统托盘 ----------

    def _init_tray(self):
        """创建系统托盘图标与右键菜单（关闭窗口时最小化到托盘）。"""
        self.tray = QSystemTrayIcon(self)
        # 优先使用窗口图标，缺失时退回空白图标避免报错
        icon = self.windowIcon()
        if icon.isNull():
            icon = QIcon.fromTheme("camera-web") or QIcon()
        self.tray.setIcon(icon)
        self.tray.setToolTip("WebSnapshotTool — 网站定时截图工具")

        menu = QMenu(self)
        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self.showNormal)
        shot_action = QAction("立即截图（已勾选）", self)
        shot_action.triggered.connect(self._on_screenshot_now)
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self._real_quit)
        menu.addAction(show_action)
        menu.addAction(shot_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)

        # 单击托盘图标：若可见则最小化到托盘，否则恢复窗口
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        """双击托盘图标切换窗口显隐。"""
        if reason == QSystemTrayIcon.DoubleClick:
            if self.isVisible():
                self.hide()
            else:
                self.showNormal()
                self.activateWindow()

    def closeEvent(self, event):
        """点击右上角关闭：最小化到系统托盘而非退出进程。"""
        if self.tray.isVisible():
            self.hide()
            self.tray.showMessage(
                "WebSnapshotTool",
                "已最小化到系统托盘，定时截图仍在后台运行。",
                QSystemTrayIcon.Information,
                2000,
            )
            event.ignore()
        else:
            event.accept()

    def _real_quit(self):
        """真正退出程序（停止定时器并关闭）。"""
        if self._timer.isActive():
            self._timer.stop()
        QApplication.quit()

    # ---------- 界面初始化 ----------

    def _init_ui(self):
        central = QWidget(self)
        root = QVBoxLayout(central)

        root.addLayout(self._build_toolbar())   # 顶部工具栏
        root.addLayout(self._build_center(), 1)  # 中间核心区（占满剩余空间）
        root.addWidget(self._build_log_area())  # 底部日志框

        self.setCentralWidget(central)

    def _build_toolbar(self):
        """顶部工具栏：左侧网站管理按钮，右侧立即截图 + 定时开关。"""
        # ---- 左侧：网站管理按钮 ----
        self.btn_add = QPushButton("添加网址")
        self.btn_import = QPushButton("导入Excel")
        self.btn_delete = QPushButton("删除选中")

        # ---- 右侧：立即截图（蓝色大按钮） ----
        self.btn_shot_now = QPushButton("立即截图")
        self.btn_shot_now.setStyleSheet(
            "QPushButton { background-color: #2196F3; color: white; border: none;"
            " border-radius: 4px; padding: 10px 24px;"
            " font-size: 15px; font-weight: bold; }"
            "QPushButton:hover { background-color: #1976D2; }"
            "QPushButton:pressed { background-color: #1565C0; }"
        )
        self.btn_shot_now.setCursor(Qt.PointingHandCursor)

        # ---- 右侧：定时开关（点击时切换文字/颜色，见 _on_toggle_timer） ----
        self.btn_timer = QPushButton("定时: 关")
        self.btn_timer.setStyleSheet(
            "QPushButton { background-color: #9E9E9E; color: white; border: none;"
            " border-radius: 4px; padding: 10px 24px;"
            " font-size: 15px; font-weight: bold; }"
        )
        self.btn_timer.setCursor(Qt.PointingHandCursor)

        # ---- 右侧第二组：暂停 / 停止 / 全选 ----
        self.btn_pause = QPushButton("暂停")
        self.btn_pause.setStyleSheet(
            "QPushButton { background-color: #FF9800; color: white; border: none;"
            " border-radius: 4px; padding: 10px 20px;"
            " font-size: 15px; font-weight: bold; }"
            "QPushButton:hover { background-color: #F57C00; }"
            "QPushButton:disabled { background-color: #BDBDBD; }"
        )
        self.btn_pause.setCursor(Qt.PointingHandCursor)
        self.btn_pause.setEnabled(False)  # 无任务时禁用

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setStyleSheet(
            "QPushButton { background-color: #F44336; color: white; border: none;"
            " border-radius: 4px; padding: 10px 20px;"
            " font-size: 15px; font-weight: bold; }"
            "QPushButton:hover { background-color: #D32F2F; }"
            "QPushButton:disabled { background-color: #BDBDBD; }"
        )
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setEnabled(False)   # 无任务时禁用

        self.btn_select_all = QPushButton("全选")
        self.btn_select_all.setStyleSheet(
            "QPushButton { background-color: #607D8B; color: white; border: none;"
            " border-radius: 4px; padding: 10px 20px;"
            " font-size: 15px; font-weight: bold; }"
            "QPushButton:hover { background-color: #455A64; }"
        )
        self.btn_select_all.setCursor(Qt.PointingHandCursor)

        toolbar = QHBoxLayout()
        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_import)
        toolbar.addWidget(self.btn_delete)
        toolbar.addWidget(self.btn_select_all)
        toolbar.addStretch(1)
        toolbar.addWidget(self.btn_shot_now)
        toolbar.addWidget(self.btn_timer)
        toolbar.addWidget(self.btn_pause)
        toolbar.addWidget(self.btn_stop)

        # 信号连接（槽函数为占位，见文件底部）
        self.btn_add.clicked.connect(self._on_add_website)
        self.btn_import.clicked.connect(self._on_import_excel)
        self.btn_delete.clicked.connect(self._on_delete_selected)
        self.btn_select_all.clicked.connect(self._on_select_all)
        self.btn_shot_now.clicked.connect(self._on_screenshot_now)
        self.btn_timer.clicked.connect(self._on_toggle_timer)
        self.btn_pause.clicked.connect(self._on_pause_resume)
        self.btn_stop.clicked.connect(self._on_stop)
        return toolbar

    def _build_center(self):
        """中间核心区：左侧网站表格 + 右侧截图设置/关于，比例 7:3。"""
        center = QHBoxLayout()
        center.addWidget(self._build_table(), 7)
        right = QVBoxLayout()
        right.addWidget(self._build_settings_group(), 1)
        right.addWidget(self._build_about_group(), 2)
        center.addLayout(right, 3)
        return center

    def _build_table(self):
        """左侧：网站列表表格。"""
        self.table = QTableWidget(0, len(TABLE_HEADERS))
        self.table.setHorizontalHeaderLabels(TABLE_HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)     # 复选框
        header.setSectionResizeMode(1, QHeaderView.Fixed)     # 序号
        header.setSectionResizeMode(3, QHeaderView.Stretch)   # 网址列自适应
        self.table.setColumnWidth(0, 60)
        self.table.setColumnWidth(1, 50)
        self.table.setColumnWidth(2, 160)
        self.table.setColumnWidth(4, 170)
        self.table.setColumnWidth(5, 110)
        return self.table

    def _build_settings_group(self):
        """右侧：截图设置面板。"""
        group = QGroupBox("截图设置")
        layout = QVBoxLayout(group)

        # 截图高度
        row_height = QHBoxLayout()
        label = QLabel("截图高度")
        label.setFixedWidth(90)
        row_height.addWidget(label)
        self.spin_height = QSpinBox()
        self.spin_height.setRange(100, 10000)
        self.spin_height.setValue(800)          # 默认 800 像素
        self.spin_height.setSuffix(" px")
        row_height.addWidget(self.spin_height)
        layout.addLayout(row_height)

        # 加载等待秒数
        row_wait = QHBoxLayout()
        label = QLabel("加载等待秒数")
        label.setFixedWidth(90)
        row_wait.addWidget(label)
        self.spin_wait = QSpinBox()
        self.spin_wait.setRange(0, 60)
        self.spin_wait.setValue(config_loader.get_wait_seconds())  # 默认 3 秒
        self.spin_wait.setSuffix(" 秒")
        row_wait.addWidget(self.spin_wait)
        layout.addLayout(row_wait)

        # 定时频率
        row_interval = QHBoxLayout()
        label = QLabel("定时频率")
        label.setFixedWidth(90)
        row_interval.addWidget(label)
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(1, 1440)
        self.spin_interval.setValue(config_loader.get_timer_interval_minutes())  # 默认 30 分钟
        self.spin_interval.setSuffix(" 分钟")
        row_interval.addWidget(self.spin_interval)
        layout.addLayout(row_interval)

        # 保存路径 + 浏览文件夹
        row_path = QHBoxLayout()
        label = QLabel("保存路径")
        label.setFixedWidth(90)
        row_path.addWidget(label)
        self.edit_save_path = QLineEdit(DEFAULT_SAVE_DIR)
        self.edit_save_path.setReadOnly(True)  # 通过按钮选择，避免手输错误
        self.edit_save_path.setToolTip("截图保存目录（点击右侧按钮更改）")
        row_path.addWidget(self.edit_save_path)
        self.btn_browse = QPushButton("更改路径")
        self.btn_browse.clicked.connect(self._on_browse_folder)
        row_path.addWidget(self.btn_browse)
        self.btn_open_dir = QPushButton("打开文件夹")
        self.btn_open_dir.clicked.connect(self._on_open_save_dir)
        row_path.addWidget(self.btn_open_dir)
        layout.addLayout(row_path)

        # 灰色超链接风格按钮：下载导入模板
        self.btn_template = QPushButton("下载导入模板")
        self.btn_template.setStyleSheet(
            "QPushButton { border: none; background: transparent;"
            " color: gray; text-decoration: underline; text-align: left; }"
        )
        self.btn_template.setCursor(Qt.PointingHandCursor)
        self.btn_template.clicked.connect(self._on_download_template)
        layout.addWidget(self.btn_template)

        layout.addStretch(1)  # 内容靠上排列
        return group

    def _build_about_group(self):
        """右侧：关于版块，展示软件名称、版本与作者信息。"""
        group = QGroupBox("关于")
        group.setMinimumHeight(200)  # 防止被布局压缩到不可见
        layout = QVBoxLayout(group)
        info = (
            "WebSnapshotTool — 网站定时截图工具\n\n"
            "作者：霜初拾.\n"
            "版本：V lsh03081221\n"
            "协议：MIT License\n\n"
            "基于 PyQt5 与 Playwright 构建，专注网页批量存档、页面留证、内容采集等"
            "场景的截图需求。支持网址增删改查、Excel 批量导入、双击编辑与数据库持久化；"
            "提供固定高度截图、失败重试、暂停/停止与定时批量截图，操作简单可靠、开箱即用。"
        )
        label = QLabel(info)
        label.setWordWrap(True)
        label.setStyleSheet("color: #555555; font-size: 12px; line-height: 1.5;")
        layout.addWidget(label)
        layout.addStretch(1)
        return group

    def _build_log_area(self):
        """底部：只读日志输出框。"""
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(160)
        self.log_text.setPlaceholderText("运行日志…")
        return self.log_text

    # ---------- 通用辅助 ----------

    def log(self, message):
        """向日志框追加一行并自动滚动到底部。"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        self.log_text.moveCursor(QTextCursor.End)

    def _create_checkbox_cell(self, checked=False):
        """生成水平垂直居中的复选框，返回 (QCheckBox, 容器控件)。"""
        checkbox = QCheckBox()
        checkbox.setChecked(checked)
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(checkbox, alignment=Qt.AlignCenter)
        return checkbox, container

    def _make_item(self, text, alignment=None):
        """构造表格项，可选设置对齐方式。"""
        item = QTableWidgetItem(str(text))
        if alignment is not None:
            item.setTextAlignment(alignment)
        return item

    def refresh_table(self):
        """清空表格，从数据库重新加载全部网站记录。返回记录数。"""
        self.table.setRowCount(0)
        websites = database.get_all_websites()
        for idx, site in enumerate(websites, start=1):
            row = self.table.rowCount()
            self.table.insertRow(row)

            checkbox, container = self._create_checkbox_cell()
            self.table.setCellWidget(row, 0, container)

            # 序号（顺带把数据库 id 存进 UserRole，供删除/更新时使用）
            seq_item = self._make_item(str(idx), Qt.AlignCenter)
            seq_item.setData(Qt.UserRole, site["id"])
            self.table.setItem(row, 1, seq_item)

            self.table.setItem(row, 2, self._make_item(site["name"]))
            self.table.setItem(row, 3, self._make_item(site["url"]))
            self.table.setItem(row, 4, self._make_item(site["last_time"] or "—", Qt.AlignCenter))

            # 状态列按颜色显示：绿色成功、红色失败、灰色等待
            status = site["last_status"] or "等待"
            status_item = self._make_item(status, Qt.AlignCenter)
            status_item.setForeground(QColor(STATUS_COLORS.get(status, "#9E9E9E")))
            self.table.setItem(row, 5, status_item)
        return len(websites)

    # ---------- 功能槽函数 ----------

    def _on_cell_double_clicked(self, row, col):
        """双击"网站名"或"网址"列：弹出对话框查看并修改该网站信息。"""
        # 仅允许编辑网站名(列2)与网址(列3)
        if col not in (2, 3):
            return
        seq_item = self.table.item(row, 1)
        site_id = seq_item.data(Qt.UserRole) if seq_item else None
        if site_id is None:
            return
        name_item = self.table.item(row, 2)
        url_item = self.table.item(row, 3)
        current_name = name_item.text() if name_item else ""
        current_url = url_item.text() if url_item else ""
        self._edit_website_dialog(site_id, current_name, current_url)

    def _edit_website_dialog(self, site_id, current_name, current_url):
        """修改网站信息对话框：编辑网站名/网址并写回数据库。"""
        dialog = QDialog(self)
        dialog.setWindowTitle("修改网站信息")
        form = QFormLayout(dialog)
        edit_name = QLineEdit(current_name)
        edit_url = QLineEdit(current_url)
        edit_url.setPlaceholderText("https://...")
        form.addRow("网站名：", edit_name)
        form.addRow("网址：", edit_url)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec_() != QDialog.Accepted:
            return
        name = edit_name.text().strip()
        url = edit_url.text().strip()
        if not name or not url:
            QMessageBox.warning(self, "输入不完整", "网站名和网址均不能为空")
            return
        # 无变化则不写库
        if name == current_name and url == current_url:
            return
        if update_website(site_id, name=name, url=url):
            self.refresh_table()
            self.log(f"已修改网站信息：{name} ({url})")
        else:
            QMessageBox.warning(self, "修改失败", "未找到对应的网站记录")

    def _on_add_website(self):
        """添加网址：弹窗输入网站名和网址，写入数据库并刷新表格。"""
        dialog = QDialog(self)
        dialog.setWindowTitle("添加网址")
        form = QFormLayout(dialog)
        edit_name = QLineEdit()
        edit_url = QLineEdit()
        edit_url.setPlaceholderText("https://...")
        form.addRow("网站名：", edit_name)
        form.addRow("网址：", edit_url)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec_() != QDialog.Accepted:
            return
        name = edit_name.text().strip()
        url = edit_url.text().strip()
        if not name or not url:
            QMessageBox.warning(self, "输入不完整", "网站名和网址均不能为空")
            return
        database.add_website(name, url)
        self.refresh_table()
        self.log(f"已添加网站：{name} ({url})")

    def _on_import_excel(self):
        """导入Excel：选择文件 → 解析 → 逐行写入数据库 → 刷新表格。"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择要导入的 Excel 文件", "",
            "Excel 文件 (*.xlsx *.xls);;所有文件 (*.*)")
        if not file_path:
            return
        try:
            rows = excel_handler.read_excel(file_path)
        except Exception as e:
            QMessageBox.warning(self, "导入失败", str(e))
            self.log(f"导入失败：{e}")
            return
        count = 0
        existing = {w["url"] for w in database.get_all_websites()}
        for name, url in rows:
            url = url.strip()
            if not name.strip() or not url:
                continue
            if url in existing:  # 已存在则跳过，避免重复
                continue
            database.add_website(name.strip(), url)
            existing.add(url)
            count += 1
            QApplication.processEvents()  # 保持界面响应；数据量大时再改为线程
        self.refresh_table()
        self.log(f"导入完成：新增 {count} 条网站记录")
        QMessageBox.information(self, "导入完成", f"成功导入 {count} 条网站记录")

    def _on_delete_selected(self):
        """删除选中：删除表格中勾选的网站记录。"""
        selected_ids = []
        for row in range(self.table.rowCount()):
            container = self.table.cellWidget(row, 0)
            checkbox = container.findChild(QCheckBox) if container else None
            if checkbox is not None and checkbox.isChecked():
                seq_item = self.table.item(row, 1)
                site_id = seq_item.data(Qt.UserRole) if seq_item else None
                if site_id is not None:
                    selected_ids.append(site_id)
        if not selected_ids:
            QMessageBox.information(self, "提示", "请先勾选要删除的网站")
            return
        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除选中的 {len(selected_ids)} 条网站记录吗？",
            QMessageBox.Yes | QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        for site_id in selected_ids:
            database.delete_website(site_id)
        self.refresh_table()
        self.log(f"已删除 {len(selected_ids)} 条网站记录")

    def _on_screenshot_now(self):
        """立即截图：对勾选的网站立即执行一次截图。"""
        self._run_snapshot(use_checked=True)

    def _on_select_all(self):
        """全选/取消全选：根据当前表格复选框状态切换。"""
        # 若当前已全部勾选，则改为全不选；否则全选
        all_checked = True
        for row in range(self.table.rowCount()):
            container = self.table.cellWidget(row, 0)
            checkbox = container.findChild(QCheckBox) if container else None
            if checkbox is not None and not checkbox.isChecked():
                all_checked = False
                break
        target = not all_checked
        for row in range(self.table.rowCount()):
            container = self.table.cellWidget(row, 0)
            checkbox = container.findChild(QCheckBox) if container else None
            if checkbox is not None:
                checkbox.setChecked(target)
        self.btn_select_all.setText("取消全选" if target else "全选")
        self.log("已全选" if target else "已取消全选")

    def _on_pause_resume(self):
        """暂停/继续：切换截图任务的挂起与恢复。"""
        if self._worker is None:
            return
        if not self._paused:
            self._worker.request_pause()
            self._paused = True
            self.btn_pause.setText("继续")
            self.log("截图任务已暂停")
        else:
            self._worker.request_resume()
            self._paused = False
            self.btn_pause.setText("暂停")
            self.log("截图任务已继续")

    def _on_stop(self):
        """停止：终止当前截图任务，剩余网站不再处理。"""
        if self._worker is None:
            return
        self._worker.request_stop()
        self.log("正在停止截图任务…（当前站点完成后结束）")
        # 禁用停止/暂停按钮，避免重复触发
        self.btn_stop.setEnabled(False)
        self.btn_pause.setEnabled(False)

    def _on_toggle_timer(self):
        """定时开关：切换定时器的启停，并更新按钮文字/颜色。"""
        if self._timer.isActive():
            self._timer.stop()
            self.btn_timer.setText("定时: 关")
            self.btn_timer.setStyleSheet(
                "QPushButton { background-color: #9E9E9E; color: white; border: none;"
                " border-radius: 4px; padding: 10px 24px;"
                " font-size: 15px; font-weight: bold; }"
            )
            self.log("定时截图已停止")
            return
        # 开启定时
        minutes = self.spin_interval.value()
        self._timer.start(int(minutes * 60 * 1000))
        self.btn_timer.setText(f"定时: 开 ({minutes}分)")
        self.btn_timer.setStyleSheet(
            "QPushButton { background-color: #4CAF50; color: white; border: none;"
            " border-radius: 4px; padding: 10px 24px;"
            " font-size: 15px; font-weight: bold; }"
        )
        self.log(f"定时截图已启动：每 {minutes} 分钟执行一次")
        # 立即执行一次
        self._run_snapshot(use_checked=False)

    def _on_timer_triggered(self):
        """定时器触发：对全部启用（enabled=1）的网站批量截图。"""
        self.log("定时任务触发：开始批量截图")
        self._run_snapshot(use_checked=False)

    def _on_browse_folder(self):
        """浏览文件夹：弹出目录选择框，更新保存路径文本框并持久化。"""
        directory = QFileDialog.getExistingDirectory(
            self, "选择截图保存目录", self.edit_save_path.text())
        if not directory:
            return
        self.edit_save_path.setText(directory)
        config_loader.set_save_dir(directory)
        self.log(f"保存路径已更新：{directory}")

    def _on_open_save_dir(self):
        """打开截图保存目录：在资源管理器中定位，方便查看已截图图片。"""
        save_dir = self.edit_save_path.text().strip() or DEFAULT_SAVE_DIR
        os.makedirs(save_dir, exist_ok=True)
        try:
            os.startfile(os.path.abspath(save_dir))
            self.log(f"已打开文件夹：{os.path.abspath(save_dir)}")
        except Exception as e:
            self.log(f"打开文件夹失败：{e}")

    def _on_download_template(self):
        """下载导入模板：生成 Excel 模板到桌面并提示。"""
        try:
            path = excel_handler.generate_template()
        except Exception as e:
            QMessageBox.warning(self, "生成失败", str(e))
            self.log(f"模板生成失败：{e}")
            return
        self.log(f"导入模板已生成：{path}")
        QMessageBox.information(self, "提示", f"模板已生成在桌面：\n{path}")

    # ---------- 截图执行（后台线程） ----------

    def _collect_targets(self, use_checked):
        """收集本次截图目标 [(id, name, url), ...]。

        :param use_checked: True=仅勾选行；False=全部 enabled=1 的网站
        """
        targets = []
        if use_checked:
            for row in range(self.table.rowCount()):
                container = self.table.cellWidget(row, 0)
                checkbox = container.findChild(QCheckBox) if container else None
                if checkbox is not None and checkbox.isChecked():
                    seq_item = self.table.item(row, 1)
                    site_id = seq_item.data(Qt.UserRole) if seq_item else None
                    name = self.table.item(row, 2).text()
                    url = self.table.item(row, 3).text()
                    if site_id is not None:
                        targets.append((site_id, name, url))
        else:
            for site in database.get_all_websites():
                if site.get("enabled", 1):
                    targets.append((site["id"], site["name"], site["url"]))
        return targets

    def _run_snapshot(self, use_checked):
        """启动后台截图线程。若已有任务在跑，则忽略本次请求。"""
        # 防御式清理：若上次线程已结束（或正在被 deleteLater 销毁），
        # 先彻底置空，避免使用已 finished 的旧 QThread 调用 start() 导致"无反应"
        if self._snapshot_thread is not None:
            if self._snapshot_thread.isRunning():
                self.log("已有截图任务正在执行，已忽略本次请求")
                return
            # 线程已结束但对象可能还在 deleteLater 队列中，强制丢弃并新建
            try:
                self._snapshot_thread.deleteLater()
            except Exception:
                pass
            self._snapshot_thread = None
            self._worker = None
        targets = self._collect_targets(use_checked)
        if not targets:
            QMessageBox.information(self, "提示", "没有可截图的网站（请先勾选或导入）")
            return

        save_dir = self.edit_save_path.text().strip() or DEFAULT_SAVE_DIR
        height = self.spin_height.value()
        wait_seconds = self.spin_wait.value()

        self._worker = SnapshotWorker(
            targets, save_dir, height, wait_seconds, SNAPSHOT_RETRIES)
        self._snapshot_thread = QThread()
        self._worker.moveToThread(self._snapshot_thread)
        self._worker.progress.connect(self._on_snapshot_progress)
        self._worker.finished.connect(self._on_snapshot_finished)
        self._worker.paused.connect(self._on_worker_paused)
        self._worker.resumed.connect(self._on_worker_resumed)
        self._snapshot_thread.started.connect(self._worker.run)
        self._snapshot_thread.finished.connect(self._on_thread_finished)
        # 任务开始时启用暂停/停止，复位暂停状态
        self._paused = False
        self.btn_pause.setText("暂停")
        self.btn_pause.setEnabled(True)
        self.btn_stop.setEnabled(True)
        self._snapshot_thread.start()
        self.log(f"开始截图：共 {len(targets)} 个网站")

    def _on_snapshot_progress(self, site_id, name, ok, msg):
        """单站截图完成回调：更新表格状态与时间，并打印日志。"""
        status = "成功" if ok else "失败"
        database.update_status(site_id, status)
        # 实时更新表格对应行
        for row in range(self.table.rowCount()):
            seq_item = self.table.item(row, 1)
            if seq_item and seq_item.data(Qt.UserRole) == site_id:
                self.table.setItem(
                    row, 4,
                    self._make_item(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), Qt.AlignCenter))
                status_item = self._make_item(status, Qt.AlignCenter)
                status_item.setForeground(QColor(STATUS_COLORS.get(status, "#9E9E9E")))
                self.table.setItem(row, 5, status_item)
                break
        if ok:
            self.log(f"✅ 截图成功：{name}")
            self.log(f"   图片已保存 → {msg}")
        else:
            self.log(f"❌ 截图失败：{name}（{msg}）")

    def _on_snapshot_finished(self, total, success):
        """全部截图完成回调。"""
        self.log(f"截图任务结束：成功 {success} / 共 {total}")

    def _on_worker_paused(self):
        """worker 真正进入暂停态时的回调（保持按钮文字一致）。"""
        self.btn_pause.setText("继续")
        self._paused = True

    def _on_worker_resumed(self):
        """worker 恢复运行的回调（保持按钮文字一致）。"""
        self.btn_pause.setText("暂停")
        self._paused = False

    def _on_thread_finished(self):
        """线程结束后清理引用并复位控制按钮。"""
        if self._snapshot_thread is not None:
            self._snapshot_thread.deleteLater()
            self._snapshot_thread = None
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        # 复位暂停/停止按钮为初始态
        self._paused = False
        self.btn_pause.setText("暂停")
        self.btn_pause.setEnabled(False)
        self.btn_stop.setEnabled(False)


class SnapshotWorker(QObject):
    """后台截图工作对象：遍历目标列表逐个截图，并通过信号上报进度。"""

    progress = pyqtSignal(int, str, bool, str)  # site_id, name, ok, msg
    finished = pyqtSignal(int, int)             # total, success
    paused = pyqtSignal()                        # 已暂停
    resumed = pyqtSignal()                       # 已恢复

    def __init__(self, targets, save_dir, height, wait_seconds, retries=2):
        super().__init__()
        self.targets = targets
        self.save_dir = save_dir
        self.height = height
        self.wait_seconds = wait_seconds
        self.retries = retries
        self._stop = False          # 停止标志
        self._paused = False        # 暂停标志
        self._pause_cond = None     # 暂停用的事件（延迟到 run 里创建）

    def request_stop(self):
        """请求停止：后续站点不再截图，已开始的站点会在可中断点退出。"""
        self._stop = True
        self.resume()   # 解除暂停以便尽快退出

    def request_pause(self):
        """请求暂停：处理完当前站点后挂起。"""
        self._paused = True

    def request_resume(self):
        """请求恢复：解除暂停。"""
        self._paused = False
        if self._pause_cond is not None:
            self._pause_cond.set()

    def resume(self):
        self.request_resume()

    def is_paused(self):
        return self._paused

    def is_stopped(self):
        return self._stop

    def _wait_if_paused(self):
        """若处于暂停状态，则阻塞直到恢复或停止。"""
        import threading
        if self._pause_cond is None:
            self._pause_cond = threading.Event()
        while self._paused and not self._stop:
            self.paused.emit()
            self._pause_cond.wait(0.2)

    def run(self):
        import threading
        self._pause_cond = threading.Event()
        total = len(self.targets)
        success = 0
        done = 0
        for site_id, name, url in self.targets:
            if self._stop:
                break
            # 站点之间检查暂停
            self._wait_if_paused()
            if self._stop:
                break
            path, ok, msg = take_screenshot(
                name, url, self.save_dir, self.height, self.wait_seconds,
                self.retries, should_abort=lambda: self._stop)
            done += 1
            if self._stop:
                # 已被中止：当前这张不计成功，剩余不再处理
                self.progress.emit(site_id, name, ok, msg or "已中止")
                break
            if ok:
                success += 1
            self.progress.emit(site_id, name, ok, msg)
        self.finished.emit(total, success)
        # 退出所在线程的事件循环，使 QThread 真正 finished，
        # 否则 exec_() 会一直空转导致 isRunning() 恒为 True，第二次截图被拦截
        thread = self.thread()
        if thread is not None:
            thread.quit()
