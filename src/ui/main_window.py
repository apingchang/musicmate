"""主視窗 - 包含四個 Tab 頁面"""

from PyQt6.QtWidgets import (
    QMainWindow, QTabWidget, QWidget, QVBoxLayout,
    QLabel, QTabBar, QMessageBox
)
from PyQt6.QtCore import Qt

from src.ui.auto_scroll_page import AutoScrollPage
from src.ui.metronome_page import MetronomePage
from src.ui.tuner_page import TunerPage
from src.ui.score_search_page import ScoreSearchPage
from src.version import get_window_title, VERSION, get_build_time_str


class MainWindow(QMainWindow):
    """練琴寶主視窗"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(get_window_title())
        self.setMinimumSize(1200, 800)

        self._setup_ui()
        self._create_menu()

    def _setup_ui(self):
        """建立 UI 介面"""
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.auto_scroll_page = AutoScrollPage()
        self.metronome_page = MetronomePage()
        self.auto_scroll_page.set_metronome(self.metronome_page.metronome)
        self.tuner_page = TunerPage()
        self.score_search_page = ScoreSearchPage()
        self.score_search_page.score_downloaded.connect(self._on_downloaded_score)
        self.tabs.addTab(self.auto_scroll_page, "自動翻譜")
        self.tabs.addTab(self.metronome_page, "節拍器")
        self.tabs.addTab(self.tuner_page, "調音器")
        self.tabs.addTab(self.score_search_page, "樂譜搜尋")

        layout.addWidget(self.tabs)

    def _create_menu(self):
        """建立選單"""
        menubar = self.menuBar()

        # 檔案選單
        file_menu = menubar.addMenu("檔案")

        open_action = file_menu.addAction("開啟樂譜...")
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self._open_file)

        print_action = file_menu.addAction("列印樂譜...")
        print_action.setShortcut("Ctrl+P")
        print_action.triggered.connect(self._print_file)

        recent_menu = file_menu.addMenu("最近開啟的檔案")
        recent_menu.setEnabled(False)  # TODO: 實作最近檔案功能

        file_menu.addSeparator()
        exit_action = file_menu.addAction("離開")
        exit_action.setShortcut("Alt+F4")
        exit_action.triggered.connect(self.close)

        # 設定選單
        settings_menu = menubar.addMenu("設定")
        prefs_action = settings_menu.addAction("偏好設定...")
        prefs_action.setShortcut("Ctrl+,")

        # 說明選單
        help_menu = menubar.addMenu("說明")
        about_action = help_menu.addAction("關於練琴寶")
        about_action.triggered.connect(self._show_about)

    def _open_file(self):
        """開啟樂譜檔案（支援 PDF / MuseScore / MusicXML / MIDI / 圖片）"""
        self.tabs.setCurrentIndex(0)
        page = self.tabs.widget(0)
        page._on_open()

    def _print_file(self):
        """列印目前已開啟的樂譜（支援所有已載入之數位譜、向量／掃描 PDF 與圖片譜）"""
        self.tabs.setCurrentIndex(0)
        self.auto_scroll_page.print_score()

    def _on_downloaded_score(self, file_path: str):
        """樂譜搜尋下載完成後自動切換至「自動翻譜」分頁並載入樂譜"""
        self.tabs.setCurrentIndex(0)
        self.auto_scroll_page.load_file(file_path)

    def _show_about(self):
        """關於對話框"""
        QMessageBox.about(
            self,
            "關於練琴寶",
            "<b>練琴寶 MusicMate</b><br>"
            f"版本：{VERSION}<br>"
            f"修改/建置時間：{get_build_time_str()}<br>"
            "© 2026 William Chang<br><br>"
            "練琴時智能助手：自動翻譜 + 節拍器<br>"
            "+ 調音器 + 樂譜搜尋<br><br>"
            "授權條款：MIT License"
        )

    def closeEvent(self, event):
        """關閉程式時的處理"""
        reply = QMessageBox.question(
            self,
            "確認離開",
            "確定要關閉練琴寶嗎？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._cleanup_all_pages()
            event.accept()
        else:
            event.ignore()

    def _cleanup_all_pages(self):
        """關閉程式前安全停止所有背景音訊、計時器與麥克風子程序"""
        try:
            if hasattr(self, "auto_scroll_page") and self.auto_scroll_page:
                self.auto_scroll_page.cleanup()
        except Exception:
            pass
        try:
            if hasattr(self, "metronome_page") and self.metronome_page:
                self.metronome_page.metronome.stop()
                self.metronome_page._practice_timer.stop()
        except Exception:
            pass
        try:
            if hasattr(self, "tuner_page") and self.tuner_page:
                self.tuner_page.tuner.stop()
                self.tuner_page.meter_widget._anim_timer.stop()
        except Exception:
            pass
        try:
            if hasattr(self, "score_search_page") and self.score_search_page:
                self.score_search_page.cleanup()
        except Exception:
            pass