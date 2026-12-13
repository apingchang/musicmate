"""樂譜搜尋服務與 UI 分頁單元測試"""

import unittest
from unittest.mock import patch

from PyQt6.QtWidgets import QApplication

from src.core.score_search import (
    ScoreSearchResult,
    ScoreSearchService,
    build_paid_platform_links,
    normalize_search_query,
    resolve_composer_only,
)
from src.ui.main_window import MainWindow


SAMPLE_MUTOPIA_HTML = """
<table class="table-bordered result-table">
<tr><td>Sonata No. 1 (1st Movement: Allegro)</td>
<td>by L. V. Beethoven (1770–1827)</td>
<td>Op. 2, No. 1</td>
<td>&nbsp;</td>
</tr><tr>
<td>for Piano</td>
<td>1794/95</td>
<td>Classical</td>
<td></td>
</tr><tr>
<td>Breitkopf &amp; Hartel</td>
<td>Public Domain</td>
<td><a href="piece-info.cgi?id=1211">More Information</a></td>
<td>2008/01/07</td>
</tr><tr>
<td><a href="https://www.mutopiaproject.org/ftp/BeethovenLv/O2/LVB_Sonate_02no1_1/LVB_Sonate_02no1_1.mid">.mid file</a></td>
<td><a href="https://www.mutopiaproject.org/ftp/BeethovenLv/O2/LVB_Sonate_02no1_1/LVB_Sonate_02no1_1-a4.pdf">A4 .pdf file</a></td>
</tr>
</table>
"""


class TestScoreSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_composer_only_alias_resolution(self):
        """驗證中英文純作曲家查詢皆可正確辨識為作曲家全曲目模式"""
        self.assertEqual(resolve_composer_only("貝多芬"), ("Beethoven", "Beethoven, Ludwig van"))
        self.assertEqual(resolve_composer_only("Beethoven"), ("Beethoven", "Beethoven, Ludwig van"))
        self.assertEqual(resolve_composer_only("莫札特"), ("Mozart", "Mozart, Wolfgang Amadeus"))
        self.assertIsNone(resolve_composer_only("Moonlight Sonata"))
        self.assertIsNone(resolve_composer_only("Yesterday"))

    def test_mutopia_html_parsing(self):
        """驗證 Mutopia Project HTML 解析可擷取曲名、作曲家、樂器、A4 向量 PDF 與 MIDI 連結"""
        items = ScoreSearchService._parse_mutopia_html(SAMPLE_MUTOPIA_HTML)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertIn("Sonata No. 1", it.title)
        self.assertIn("Op. 2, No. 1", it.title)
        self.assertIn("Beethoven", it.composer)
        self.assertEqual(it.instrument, "Piano")
        self.assertTrue(it.is_free)
        self.assertTrue(it.pdf_url.endswith("-a4.pdf"))
        self.assertTrue(it.midi_url.endswith(".mid"))

    def test_composer_only_search_combines_multi_platforms(self):
        """驗證只輸入作曲家名稱時並行彙整 Mutopia、Wikimedia、Internet Archive 與 IMSLP 四大平台曲目"""
        mut_mock = [
            ScoreSearchResult(
                title="Sonata No. 1",
                composer="L. V. Beethoven",
                instrument="Piano",
                opus="Op. 2",
                source="Mutopia Project（免費向量 PDF）",
                is_free=True,
                pdf_url="https://example.com/s1-a4.pdf",
                midi_url="https://example.com/s1.mid",
                platform_id="mutopia",
            )
        ]
        wiki_mock = [
            ScoreSearchResult(
                title="Beethoven Fur Elise",
                composer="Beethoven",
                instrument="PDF 樂譜",
                opus="",
                source="Wikimedia（免費 PDF）",
                is_free=True,
                pdf_url="https://upload.wikimedia.org/wikipedia/commons/beethoven-elise.pdf",
                platform_id="wikimedia",
            )
        ]
        ia_mock = [
            ScoreSearchResult(
                title="Beethoven Piano Sonatas Complete",
                composer="Beethoven",
                instrument="歷史／公版樂譜 PDF",
                opus="",
                source="Internet Archive（免費公版）",
                is_free=True,
                page_url="https://archive.org/details/beethoven-sonatas",
                platform_id="archive",
            )
        ]
        imslp_mock = [
            ScoreSearchResult(
                title="Violin Sonata No. 5, Op. 24",
                composer="Beethoven, Ludwig van",
                instrument="IMSLP 完整總譜／分譜",
                opus="",
                source="IMSLP（免費公版庫）",
                is_free=True,
                page_url="https://imslp.org/wiki/Violin_Sonata_No.5,_Op.24_(Beethoven,_Ludwig_van)",
                platform_id="imslp",
            )
        ]
        with patch.object(ScoreSearchService, "search_mutopia", return_value=mut_mock) as m_mut, \
             patch.object(ScoreSearchService, "search_wikimedia", return_value=wiki_mock) as m_wiki, \
             patch.object(ScoreSearchService, "search_internet_archive", return_value=ia_mock) as m_ia, \
             patch.object(ScoreSearchService, "search_imslp_by_composer", return_value=imslp_mock) as m_imslp:
            results, has_free = ScoreSearchService.search("貝多芬")
            self.assertTrue(has_free)
            self.assertEqual(len(results), 4)
            self.assertEqual([r.platform_id for r in results], ["mutopia", "wikimedia", "archive", "imslp"])
            m_mut.assert_called_once()
            m_wiki.assert_called_once()
            m_ia.assert_called_once()
            m_imslp.assert_called_once_with("Beethoven, Ludwig van", limit=50)

            # 驗證單平台篩選只呼叫指定平台
            only_wiki, ok_w = ScoreSearchService.search("貝多芬", platforms=["wikimedia"])
            self.assertTrue(ok_w)
            self.assertEqual(len(only_wiki), 1)
            self.assertEqual(only_wiki[0].platform_id, "wikimedia")

    def test_chinese_piece_query_normalization(self):
        """驗證中文作曲家與常見中文曲名關鍵字可正確轉譯為國際英文檢索詞"""
        q = normalize_search_query("貝多芬 月光奏鳴曲")
        self.assertIn("Beethoven", q)
        self.assertIn("Moonlight Sonata", q)
        q2 = normalize_search_query("莫札特 土耳其進行曲")
        self.assertIn("Mozart", q2)
        self.assertIn("Turkish March", q2)

    def test_empty_free_results_fallback_to_paid_links(self):
        """驗證免費公版查無結果時自動回傳 5 大合法付費正版平台連結"""
        with patch.object(ScoreSearchService, "search_mutopia", return_value=[]), \
             patch.object(ScoreSearchService, "search_wikimedia", return_value=[]), \
             patch.object(ScoreSearchService, "search_internet_archive", return_value=[]), \
             patch.object(ScoreSearchService, "search_imslp_keyword", return_value=[]):
            results, has_free = ScoreSearchService.search("Yesterday Beatles")
            self.assertFalse(has_free)
            self.assertEqual(len(results), 5)
            self.assertTrue(all(not r.is_free for r in results))
            self.assertTrue(all(r.page_url.startswith("https://") for r in results))
            sources = [r.source for r in results]
            self.assertTrue(any("MuseScore" in s for s in sources))
            self.assertTrue(any("Sheet Music Direct" in s for s in sources))
            self.assertTrue(any("Virtual Sheet Music" in s for s in sources))

    def test_main_window_fourth_tab_is_score_search(self):
        """驗證主視窗第 4 分頁已由「樂譜播放」改為「樂譜搜尋」並能正確渲染多平台／付費表格"""
        win = MainWindow()
        try:
            self.assertEqual(win.tabs.tabText(3), "樂譜搜尋")
            page = win.score_search_page
            self.assertEqual(page.platform_combo.count(), 6)
            self.assertIn("Beethoven", page._build_musescore_url("貝多芬 月光"))
            paid_links = build_paid_platform_links("Yesterday")
            page._on_search_finished("Yesterday", paid_links, False)
            self.assertEqual(page.table.rowCount(), 5)
            self.assertIn("付費正版", page.info_banner.text())
        finally:
            win._cleanup_all_pages()
            win.deleteLater()


if __name__ == "__main__":
    unittest.main()
