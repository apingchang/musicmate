"""樂譜搜尋頁面 - 搜尋免費公版樂譜（Mutopia Project + IMSLP）並支援一鍵下載匯入，無免費結果時提供合法付費正版連結。"""

import os
import urllib.parse
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.core.score_search import (
    ScoreSearchResult,
    ScoreSearchService,
    build_paid_platform_links,
    normalize_search_query,
)


class _SearchWorker(QThread):
    """背景執行線上樂譜搜尋，避免阻塞主畫面"""

    finished_results = pyqtSignal(str, list, bool)  # (query, results, has_free)
    failed = pyqtSignal(str)

    def __init__(
        self,
        query: str,
        instrument_filter: str = "",
        platforms: Optional[List[str]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._query = query
        self._instrument_filter = instrument_filter
        self._platforms = platforms

    def run(self):
        try:
            results, has_free = ScoreSearchService.search(
                self._query,
                instrument_filter=self._instrument_filter,
                platforms=self._platforms,
            )
            self.finished_results.emit(self._query, results, has_free)
        except Exception as exc:
            self.failed.emit(str(exc))


class _DownloadWorker(QThread):
    """背景下載樂譜 PDF / MIDI 檔案"""

    downloaded = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, url: str, dest_dir: str, filename_hint: str, parent=None):
        super().__init__(parent)
        self._url = url
        self._dest_dir = dest_dir
        self._filename_hint = filename_hint

    def run(self):
        try:
            saved = ScoreSearchService.download_file(
                self._url,
                dest_dir=self._dest_dir,
                filename_hint=self._filename_hint,
            )
            self.downloaded.emit(str(saved))
        except Exception as exc:
            self.failed.emit(str(exc))


class ScoreSearchPage(QWidget):
    """樂譜搜尋頁面：支援作曲家全曲目瀏覽、免費公版一鍵下載與付費正版平台連結"""

    score_downloaded = pyqtSignal(str)  # 下載完成後通知主視窗自動切換至「自動翻譜」開啟

    DEFAULT_DOWNLOAD_DIR = "/home/aping/下載/MusicScore"

    INSTRUMENT_OPTIONS = [
        ("全部樂器", ""),
        ("鋼琴 Piano", "Piano"),
        ("小提琴 Violin", "Violin"),
        ("中提琴 Viola", "Viola"),
        ("大提琴 Cello", "Cello"),
        ("長笛 Flute", "Flute"),
        ("吉他 Guitar", "Guitar"),
        ("管弦／重奏 Ensemble", "Strings"),
    ]

    PLATFORM_OPTIONS = [
        ("全部平台 (4 庫)", ""),
        ("Mutopia（向量 PDF）", "mutopia"),
        ("Wikimedia（免費 PDF）", "wikimedia"),
        ("Internet Archive", "archive"),
        ("IMSLP（公版總譜）", "imslp"),
        ("MuseScore／付費官方平台", "paid"),
    ]

    QUICK_COMPOSERS = [
        "貝多芬",
        "莫札特",
        "巴哈",
        "蕭邦",
        "舒伯特",
        "韋瓦第",
        "德布西",
        "布拉姆斯",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._search_worker: Optional[_SearchWorker] = None
        self._download_worker: Optional[_DownloadWorker] = None
        self._last_query: str = ""
        self._last_results: List[ScoreSearchResult] = []
        self._setup_ui()

    def _get_download_dir(self) -> str:
        if os.path.isdir(self.DEFAULT_DOWNLOAD_DIR):
            return self.DEFAULT_DOWNLOAD_DIR
        fallback = Path.home() / "Downloads" / "MusicScore"
        fallback.mkdir(parents=True, exist_ok=True)
        return str(fallback)

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(10)

        # 1. 頂部搜尋列
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        lbl = QLabel("🔍 樂譜搜尋：")
        lbl.setStyleSheet("font-weight: bold; font-size: 14px;")
        top_row.addWidget(lbl)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "輸入曲名或作曲家（例：貝多芬、Beethoven、Moonlight Sonata、Yesterday）..."
        )
        self.search_input.setMinimumHeight(34)
        self.search_input.setStyleSheet(
            "QLineEdit { padding: 4px 10px; font-size: 14px; border: 1px solid #cbd5e1; border-radius: 6px; }"
            "QLineEdit:focus { border: 1.5px solid #2563eb; }"
        )
        self.search_input.returnPressed.connect(self._on_search)
        top_row.addWidget(self.search_input, stretch=1)

        self.instrument_combo = QComboBox()
        self.instrument_combo.setMinimumHeight(34)
        for disp, val in self.INSTRUMENT_OPTIONS:
            self.instrument_combo.addItem(disp, val)
        top_row.addWidget(self.instrument_combo)

        self.platform_combo = QComboBox()
        self.platform_combo.setMinimumHeight(34)
        self.platform_combo.setToolTip("選擇要同時搜尋的免費公版樂譜平台（預設並行搜尋全部 4 大平台）")
        for disp, val in self.PLATFORM_OPTIONS:
            self.platform_combo.addItem(disp, val)
        top_row.addWidget(self.platform_combo)

        self.search_btn = QPushButton("🔍 搜尋")
        self.search_btn.setMinimumHeight(34)
        self.search_btn.setMinimumWidth(96)
        self.search_btn.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: white; font-weight: bold; "
            "border-radius: 6px; padding: 4px 14px; font-size: 14px; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
            "QPushButton:disabled { background-color: #94a3b8; }"
        )
        self.search_btn.clicked.connect(self._on_search)
        top_row.addWidget(self.search_btn)

        self.musescore_btn = QPushButton("🎵 MuseScore")
        self.musescore_btn.setMinimumHeight(34)
        self.musescore_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.musescore_btn.setToolTip("以瀏覽器開啟 MuseScore 官方搜尋頁（可登入下載 .mscz / .mxl 數位樂譜）")
        self.musescore_btn.setStyleSheet(
            "QPushButton { background-color: #0f766e; color: white; font-weight: bold; "
            "border-radius: 6px; padding: 4px 12px; font-size: 13px; }"
            "QPushButton:hover { background-color: #115e59; }"
        )
        self.musescore_btn.clicked.connect(self._on_open_musescore)
        top_row.addWidget(self.musescore_btn)

        root.addLayout(top_row)

        # 2. 熱門作曲家快速瀏覽列
        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        q_lbl = QLabel("快速瀏覽作曲家全曲目：")
        q_lbl.setStyleSheet("color: #475569; font-size: 12px;")
        quick_row.addWidget(q_lbl)

        for comp_name in self.QUICK_COMPOSERS:
            btn = QPushButton(comp_name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { background-color: #f1f5f9; color: #1e293b; border: 1px solid #cbd5e1; "
                "border-radius: 12px; padding: 3px 10px; font-size: 12px; }"
                "QPushButton:hover { background-color: #e2e8f0; border-color: #94a3b8; }"
            )
            btn.clicked.connect(lambda _checked=False, name=comp_name: self._search_quick_composer(name))
            quick_row.addWidget(btn)

        quick_row.addStretch()

        self.show_paid_btn = QPushButton("🛒 查看付費正版連結")
        self.show_paid_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_paid_btn.setVisible(False)
        self.show_paid_btn.setStyleSheet(
            "QPushButton { background-color: #fff7ed; color: #c2410c; border: 1px solid #fdba74; "
            "border-radius: 6px; padding: 3px 10px; font-size: 12px; font-weight: bold; }"
            "QPushButton:hover { background-color: #ffedd5; }"
        )
        self.show_paid_btn.clicked.connect(self._on_show_paid_links)
        quick_row.addWidget(self.show_paid_btn)

        root.addLayout(quick_row)

        # 3. 提示橫幅（免費結果統計 或 查無免費公版改列付費連結提示）
        self.info_banner = QLabel(
            "💡 多平台並行搜尋（Mutopia Project + Wikimedia Commons + Internet Archive + IMSLP）："
            "輸入「作曲家名字」或「中英文曲名」（如：貝多芬 月光、Mozart）可一次彙整各平台免費公版樂譜；"
            "若查無免費版本，將自動列出 5 大合法付費正版平台連結。"
        )
        self.info_banner.setWordWrap(True)
        self.info_banner.setStyleSheet(
            "background-color: #eff6ff; color: #1e40af; border: 1px solid #bfdbfe; "
            "border-radius: 6px; padding: 8px 12px; font-size: 13px;"
        )
        root.addWidget(self.info_banner)

        # 4. 搜尋結果表格
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["曲目名稱", "作曲家", "樂器／編制", "來源／授權", "下載／連結"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 230)
        root.addWidget(self.table, stretch=1)

        # 5. 底部狀態列
        self.status_label = QLabel(f"下載儲存資料夾：{self._get_download_dir()}")
        self.status_label.setStyleSheet("color: #64748b; font-size: 12px;")
        root.addWidget(self.status_label)

    def _search_quick_composer(self, composer_name: str):
        self.search_input.setText(composer_name)
        self._on_search()

    def _build_musescore_url(self, raw_query: str = "") -> str:
        """組裝 MuseScore 官方搜尋網址（支援中文曲名自動轉譯為英文關鍵字）。"""
        q = (raw_query or "").strip()
        if not q:
            return "https://musescore.com/sheetmusic"
        norm_q = normalize_search_query(q) or q
        return f"https://musescore.com/sheetmusic?text={urllib.parse.quote_plus(norm_q)}"

    def _on_open_musescore(self):
        """開啟瀏覽器前往 MuseScore 官方搜尋頁（下載 .mscz / .mxl 數位檔）。"""
        url = self._build_musescore_url(self.search_input.text())
        QDesktopServices.openUrl(QUrl(url))
        self.status_label.setText(f"已開啟 MuseScore 搜尋頁：{url}")

    def _on_search(self):
        query = self.search_input.text().strip()
        if not query:
            self.info_banner.setText("請先輸入曲名或作曲家名稱再搜尋。")
            return
        if self._search_worker and self._search_worker.isRunning():
            return

        self._last_query = query
        inst_filter = self.instrument_combo.currentData() or ""
        plat_val = self.platform_combo.currentData() or ""
        if plat_val == "paid":
            paid_links = build_paid_platform_links(normalize_search_query(query) or query)
            self._last_results = paid_links
            self.show_paid_btn.setVisible(False)
            self.info_banner.setStyleSheet(
                "background-color: #fff7ed; color: #9a3412; border: 1px solid #fdba74; "
                "border-radius: 6px; padding: 8px 12px; font-size: 13px;"
            )
            self.info_banner.setText(
                f"🎵 已列出「{query}」的 MuseScore 與 5 大官方／正版樂譜平台連結（點擊可前往瀏覽器下載 .mscz / .mxl / PDF）。"
            )
            self._populate_table(paid_links)
            self.status_label.setText(f"已顯示 {len(paid_links)} 個官方／付費平台連結")
            return
        platforms = [plat_val] if plat_val else None
        plat_desc = self.platform_combo.currentText() if plat_val else "Mutopia + Wikimedia + Internet Archive + IMSLP"
        self.search_btn.setEnabled(False)
        self.search_btn.setText("搜尋中...")
        self.show_paid_btn.setVisible(False)
        self.table.setRowCount(0)
        self.info_banner.setStyleSheet(
            "background-color: #eff6ff; color: #1e40af; border: 1px solid #bfdbfe; "
            "border-radius: 6px; padding: 8px 12px; font-size: 13px;"
        )
        self.info_banner.setText(f"⏳ 正在多平台並行搜尋（{plat_desc}）：「{query}」...")
        self.status_label.setText("多平台並行連線搜尋中，請稍候...")

        self._search_worker = _SearchWorker(
            query,
            instrument_filter=inst_filter,
            platforms=platforms,
            parent=self,
        )
        self._search_worker.finished_results.connect(self._on_search_finished)
        self._search_worker.failed.connect(self._on_search_failed)
        self._search_worker.start()

    def _on_search_finished(self, query: str, results: List[ScoreSearchResult], has_free: bool):
        self.search_btn.setEnabled(True)
        self.search_btn.setText("🔍 搜尋")
        self._last_results = results

        if has_free:
            direct_cnt = sum(1 for r in results if r.pdf_url or r.midi_url)
            counts = {}
            for r in results:
                pid = r.platform_id or (
                    "mutopia" if "Mutopia" in r.source else (
                        "wikimedia" if "Wikimedia" in r.source else (
                            "archive" if "Archive" in r.source else "imslp"
                        )
                    )
                )
                counts[pid] = counts.get(pid, 0) + 1
            lbl_map = [
                ("mutopia", "Mutopia"),
                ("wikimedia", "Wikimedia"),
                ("archive", "Archive"),
                ("imslp", "IMSLP"),
            ]
            breakdown = " • ".join(f"{name} {counts[k]}" for k, name in lbl_map if counts.get(k, 0) > 0)
            self.info_banner.setStyleSheet(
                "background-color: #f0fdf4; color: #166534; border: 1px solid #bbf7d0; "
                "border-radius: 6px; padding: 8px 12px; font-size: 13px;"
            )
            self.info_banner.setText(
                f"✅ 共找到 {len(results)} 首「{query}」免費公版樂譜（{breakdown}），"
                f"其中 {direct_cnt} 首可直接一鍵下載 PDF／MIDI 並載入演奏。"
            )
            self.show_paid_btn.setVisible(True)
            self.status_label.setText(
                f"搜尋完成：{len(results)} 筆免費結果（{breakdown}）  |  下載資料夾：{self._get_download_dir()}"
            )
        else:
            self.info_banner.setStyleSheet(
                "background-color: #fff7ed; color: #9a3412; border: 1px solid #fed7aa; "
                "border-radius: 6px; padding: 8px 12px; font-size: 13px; font-weight: bold;"
            )
            self.info_banner.setText(
                f"⚠️ 免費公版樂譜庫查無「{query}」（此曲可能仍在版權保護期內）。"
                "以下為您列出合法付費正版樂譜平台連結，點擊即可開啟瀏覽器前往選購下載："
            )
            self.show_paid_btn.setVisible(False)
            self.status_label.setText(
                f"查無免費公版結果，已列出 {len(results)} 個付費正版平台連結。"
            )

        self._populate_table(results)

    def _on_search_failed(self, err_msg: str):
        self.search_btn.setEnabled(True)
        self.search_btn.setText("🔍 搜尋")
        self.info_banner.setStyleSheet(
            "background-color: #fef2f2; color: #991b1b; border: 1px solid #fecaca; "
            "border-radius: 6px; padding: 8px 12px; font-size: 13px;"
        )
        self.info_banner.setText(f"❌ 搜尋失敗（請檢查網路連線）：{err_msg}")
        self.status_label.setText("搜尋失敗。")

    def _on_show_paid_links(self):
        if not self._last_query:
            return
        paid = build_paid_platform_links(self._last_query)
        self.info_banner.setStyleSheet(
            "background-color: #fff7ed; color: #9a3412; border: 1px solid #fed7aa; "
            "border-radius: 6px; padding: 8px 12px; font-size: 13px;"
        )
        self.info_banner.setText(
            f"🛒 以下為「{self._last_query}」的合法付費正版樂譜平台連結（點擊將於瀏覽器開啟）："
        )
        self._populate_table(paid)

    def _populate_table(self, results: List[ScoreSearchResult]):
        self.table.setRowCount(len(results))
        bold_font = QFont()
        bold_font.setBold(True)

        for row, item in enumerate(results):
            t_item = QTableWidgetItem(item.title)
            t_item.setFont(bold_font)
            t_item.setToolTip(item.title)
            self.table.setItem(row, 0, t_item)
            self.table.setItem(row, 1, QTableWidgetItem(item.composer))
            self.table.setItem(row, 2, QTableWidgetItem(item.instrument))
            self.table.setItem(row, 3, QTableWidgetItem(item.source))

            # 操作欄按鈕組
            act_w = QWidget()
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(4, 3, 4, 3)
            act_l.setSpacing(6)

            if item.is_free and (item.pdf_url or item.midi_url):
                if item.pdf_url:
                    pdf_btn = QPushButton("⬇ 下載 PDF")
                    pdf_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    pdf_btn.setStyleSheet(
                        "QPushButton { background-color: #16a34a; color: white; font-weight: bold; "
                        "border-radius: 4px; padding: 4px 10px; font-size: 12px; }"
                        "QPushButton:hover { background-color: #15803d; }"
                    )
                    pdf_btn.clicked.connect(
                        lambda _c=False, u=item.pdf_url, fn=f"{item.composer}_{item.title}": self._start_download(u, fn)
                    )
                    act_l.addWidget(pdf_btn)
                if item.midi_url:
                    mid_btn = QPushButton("🎵 MIDI")
                    mid_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    mid_btn.setStyleSheet(
                        "QPushButton { background-color: #0284c7; color: white; font-weight: bold; "
                        "border-radius: 4px; padding: 4px 8px; font-size: 12px; }"
                        "QPushButton:hover { background-color: #0369a1; }"
                    )
                    mid_btn.clicked.connect(
                        lambda _c=False, u=item.midi_url, fn=f"{item.composer}_{item.title}": self._start_download(u, fn)
                    )
                    act_l.addWidget(mid_btn)
            elif item.is_free and item.page_url:
                open_lbl = (
                    "🌐 前往 Archive 下載"
                    if (item.platform_id == "archive" or "Archive" in item.source)
                    else "🌐 前往 IMSLP 下載"
                )
                open_btn = QPushButton(open_lbl)
                open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                open_btn.setStyleSheet(
                    "QPushButton { background-color: #2563eb; color: white; font-weight: bold; "
                    "border-radius: 4px; padding: 4px 10px; font-size: 12px; }"
                    "QPushButton:hover { background-color: #1d4ed8; }"
                )
                open_btn.clicked.connect(lambda _c=False, u=item.page_url: self._open_url(u))
                act_l.addWidget(open_btn)
            elif item.page_url:
                buy_btn = QPushButton("🛒 前往付費下載")
                buy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                buy_btn.setStyleSheet(
                    "QPushButton { background-color: #ea580c; color: white; font-weight: bold; "
                    "border-radius: 4px; padding: 4px 12px; font-size: 12px; }"
                    "QPushButton:hover { background-color: #c2410c; }"
                )
                buy_btn.clicked.connect(lambda _c=False, u=item.page_url: self._open_url(u))
                act_l.addWidget(buy_btn)

            act_l.addStretch()
            self.table.setCellWidget(row, 4, act_w)

    def _start_download(self, url: str, filename_hint: str):
        if self._download_worker and self._download_worker.isRunning():
            self.status_label.setText("⏳ 已有樂譜正在下載中，請稍候...")
            return
        dest_dir = self._get_download_dir()
        self.status_label.setText(f"⬇ 正在下載樂譜至 {dest_dir} ...")
        self._download_worker = _DownloadWorker(url, dest_dir, filename_hint, parent=self)
        self._download_worker.downloaded.connect(self._on_download_finished)
        self._download_worker.failed.connect(self._on_download_failed)
        self._download_worker.start()

    def _on_download_finished(self, local_path: str):
        self.status_label.setText(f"✅ 下載完成，已自動開啟：{local_path}")
        self.score_downloaded.emit(local_path)

    def _on_download_failed(self, err_msg: str):
        self.status_label.setText(f"❌ 下載失敗：{err_msg}")
        QMessageBox.warning(self, "下載失敗", f"無法下載此樂譜檔案：\n{err_msg}")

    def _open_url(self, url: str):
        QDesktopServices.openUrl(QUrl(url))
        self.status_label.setText(f"🌐 已於瀏覽器開啟：{url}")

    def cleanup(self):
        """視窗關閉前安全結束背景執行緒"""
        for w in (self._search_worker, self._download_worker):
            if w is not None and w.isRunning():
                w.quit()
                w.wait(1000)
