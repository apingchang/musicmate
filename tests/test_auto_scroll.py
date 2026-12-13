"""自動翻譜與樂譜載入測試"""

import unittest
import tempfile
import os
import fitz
from PIL import Image
from PyQt6.QtWidgets import QApplication

# 確保在無顯示器環境下建立 headless QApplication
os.environ["QT_QPA_PLATFORM"] = "offscreen"
app = QApplication.instance()
if not app:
    app = QApplication([])

from src.ui.auto_scroll_page import AutoScrollPage


class TestAutoScrollPage(unittest.TestCase):
    def setUp(self):
        self.page = AutoScrollPage()
        self.temp_files = []

    def tearDown(self):
        for f in self.temp_files:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except Exception:
                    pass

    def _create_dummy_pdf(self, pages=2):
        doc = fitz.open()
        for i in range(pages):
            p = doc.new_page(width=500, height=700)
            p.draw_rect(fitz.Rect(20, 20, 480, 680), color=(0, 0, 0))
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        doc.save(path)
        doc.close()
        self.temp_files.append(path)
        return path

    def _create_dummy_image(self, ext=".png"):
        fd, path = tempfile.mkstemp(suffix=ext)
        os.close(fd)
        img = Image.new("RGB", (600, 800), color=(255, 255, 255))
        img.save(path)
        self.temp_files.append(path)
        return path

    def test_load_pdf(self):
        pdf_path = self._create_dummy_pdf(pages=3)
        res = self.page.load_file(pdf_path)
        self.assertTrue(res)
        self.assertEqual(self.page._page_count, 3)
        self.assertEqual(len(self.page._raw_pixmaps), 3)
        self.assertIn("3 頁", self.page.page_label.text())

    def test_load_image(self):
        img_path = self._create_dummy_image(ext=".jpg")
        res = self.page.load_file(img_path)
        self.assertTrue(res)
        self.assertEqual(self.page._page_count, 1)
        self.assertEqual(len(self.page._raw_pixmaps), 1)
        self.assertIn("1 頁", self.page.page_label.text())

    def test_play_and_speed(self):
        pdf_path = self._create_dummy_pdf(pages=2)
        self.page.load_file(pdf_path)
        
        # 預設非播放狀態
        self.assertFalse(self.page._is_playing)
        
        # 開始播放
        self.page._on_play_toggle()
        self.assertTrue(self.page._is_playing)
        self.assertTrue(self.page._scroll_timer.isActive())
        
        # 調整速度
        self.page.speed_spin.setValue(2.0)  # 2.0x（可直接輸入或上下微調，步進 0.1）
        self.assertEqual(self.page._scroll_speed, 2.0)
        self.assertEqual(self.page.speed_spin.text(), "2.0x")
        self.page.speed_spin.stepUp()
        self.assertAlmostEqual(self.page._scroll_speed, 2.1)
        
        # 暫停播放
        self.page._on_play_toggle()
        self.assertFalse(self.page._is_playing)
        self.assertFalse(self.page._scroll_timer.isActive())

    def test_zoom_adjust(self):
        img_path = self._create_dummy_image(ext=".png")
        self.page.load_file(img_path)
        init_zoom = self.page._zoom_factor
        self.page._adjust_zoom(0.2)
        self.assertAlmostEqual(self.page._zoom_factor, init_zoom + 0.2, places=1)

    def test_floating_last_measure_preturn_across_zoom_levels(self):
        """驗證不同縮放倍率下，演奏到目前顯示畫面最後一小節時會浮動顯示並預先翻至下一畫面，進入下一小節自動收起。"""
        from PyQt6.QtGui import QPixmap, QColor
        from src.core.score_analyzer import ScoreAnalysis, PageAnalysis, StaffInfo, MeasureInfo, NoteEvent

        # 建立 2 頁、每頁 3 個系統、每系統 4 小節（共 24 小節）的測試樂譜
        raw_pms = []
        pages = []
        all_events = []
        ev_idx = 0
        m_num = 0
        cur_b = 0.0
        sys_g = 0
        for p_i in range(2):
            pm = QPixmap(800, 1200)
            pm.fill(QColor(255, 255, 255))
            raw_pms.append(pm)
            pa = PageAnalysis(page_index=p_i, width=800, height=1200, skew_angle=0.0)
            for s_i in range(3):
                y_top = 0.08 + s_i * 0.30
                y_bot = y_top + 0.14
                st = StaffInfo(
                    page_index=p_i,
                    staff_index=s_i,
                    y_top_norm=y_top,
                    y_bot_norm=y_bot,
                    x_left_norm=0.06,
                    x_right_norm=0.94,
                    spacing_norm=0.015,
                    clef="treble",
                    system_index=sys_g,
                    system_staff_indices=[s_i],
                )
                for m_pos in range(4):
                    m_num += 1
                    x1 = 0.08 + m_pos * 0.21
                    x2 = x1 + 0.21
                    mi = MeasureInfo(
                        page_index=p_i,
                        staff_index=s_i,
                        measure_number=m_num,
                        x_start_norm=x1,
                        x_end_norm=x2,
                        y_top_norm=y_top,
                        y_bot_norm=y_bot,
                        beat_start=cur_b,
                        beat_end=cur_b + 4.0,
                    )
                    for k_b in range(4):
                        ev_idx += 1
                        ne = NoteEvent(
                            event_index=ev_idx,
                            page_index=p_i,
                            staff_index=s_i,
                            measure_number=m_num,
                            note_index_in_measure=k_b + 1,
                            notes_in_measure=4,
                            x_norm=x1 + (k_b + 0.3) * 0.05,
                            y_norm=(y_top + y_bot) * 0.5,
                            beat_offset=cur_b + float(k_b),
                            duration_beats=1.0,
                            midi_note=60 + k_b,
                            note_name="C4",
                            note_type="四分音符",
                            system_index=sys_g,
                        )
                        mi.notes.append(ne)
                        pa.events.append(ne)
                        all_events.append(ne)
                    st.measures.append(mi)
                    cur_b += 4.0
                pa.staves.append(st)
                sys_g += 1
            pages.append(pa)

        analysis = ScoreAnalysis(
            pages=pages,
            events=all_events,
            total_beats=cur_b,
            total_measures=m_num,
            beats_per_measure=4.0,
        )

        self.page._synth.enabled = False
        self.page.placeholder_label.hide()
        self.page._raw_pixmaps = raw_pms
        self.page._enhanced_pixmaps = raw_pms
        self.page._page_count = 2
        self.page._analysis = analysis
        self.page.resize(960, 720)
        self.page.show()
        QApplication.processEvents()

        # 情境 A：放大至 1.2x（單畫面僅容納 1 個系統 -> M4 應觸發浮動並預翻至系統 1）
        self.page._zoom_factor = 1.2
        self.page._update_view_scale()
        QApplication.processEvents()
        self.page.scroll_area.verticalScrollBar().setValue(0)
        self.page._is_playing = True
        self.page._count_in_active = False

        # M1~M3 不應觸發浮動
        for b_test in (0.1, 4.1, 8.1):
            self.page._current_beat = b_test
            self.page._sync_playhead_visual(scroll_to_staff=True)
            self.assertFalse(self.page.floating_measure_overlay.isVisible())

        scroll_before_m4 = self.page.scroll_area.verticalScrollBar().value()
        # 進入 M4（本畫面最後一小節）-> 立即浮動並預先翻至系統 1（M5）
        self.page._current_beat = 12.1
        self.page._sync_playhead_visual(scroll_to_staff=True)
        self.assertTrue(self.page.floating_measure_overlay.isVisible())
        self.assertEqual(self.page._floating_measure_key, (0, 4, 1))
        self.assertGreater(self.page.scroll_area.verticalScrollBar().value(), scroll_before_m4 + 50)

        # M4 中段持續更新浮動視窗內游標 X
        x_before = self.page.floating_measure_overlay._cursor_x_norm
        self.page._current_beat = 14.5
        self.page._sync_playhead_visual(scroll_to_staff=True)
        self.assertTrue(self.page.floating_measure_overlay.isVisible())
        self.assertGreater(self.page.floating_measure_overlay._cursor_x_norm, x_before)

        # 進入 M5 -> 浮動視窗自動收起
        self.page._current_beat = 16.1
        self.page._sync_playhead_visual(scroll_to_staff=True)
        self.assertFalse(self.page.floating_measure_overlay.isVisible())

        # 情境 B：縮小至 0.65x（單畫面可同時容納系統 0 與系統 1 -> M4 不浮動，直到 M8 才浮動並預翻至系統 2！）
        self.page._zoom_factor = 0.65
        self.page._update_view_scale()
        QApplication.processEvents()
        QApplication.processEvents()
        self.page.scroll_area.verticalScrollBar().setValue(0)
        self.page._is_playing = True
        self.page._current_beat = 12.1  # M4
        self.page._sync_playhead_visual(scroll_to_staff=True)
        self.assertFalse(self.page.floating_measure_overlay.isVisible())

        scroll_before_m8 = self.page.scroll_area.verticalScrollBar().value()
        self.page._current_beat = 28.1  # M8（系統 1 最後一小節，系統 2 在畫面外）
        self.page._sync_playhead_visual(scroll_to_staff=True)
        self.assertTrue(self.page.floating_measure_overlay.isVisible())
        self.assertEqual(self.page._floating_measure_key, (0, 8, 1))
        self.assertGreater(self.page.scroll_area.verticalScrollBar().value(), scroll_before_m8 + 30)

        # 停止播放立即收起浮動視窗
        self.page._stop_playing()
        self.assertFalse(self.page.floating_measure_overlay.isVisible())
        self.page.hide()

    def test_metronome_pulse_per_time_signature(self):
        """驗證自動翻譜節拍器依拍號真實拍點打拍（例如 2/2 每小節打 2 拍、6/8 打 2 大拍、4/4 打 4 拍）。"""
        self.assertEqual(AutoScrollPage._metronome_pulse_info("2/2"), (2, 2.0))
        self.assertEqual(AutoScrollPage._metronome_pulse_info("4/4"), (4, 1.0))
        self.assertEqual(AutoScrollPage._metronome_pulse_info("3/4"), (3, 1.0))
        self.assertEqual(AutoScrollPage._metronome_pulse_info("2/4"), (2, 1.0))
        self.assertEqual(AutoScrollPage._metronome_pulse_info("6/8"), (2, 1.5))
        self.assertEqual(AutoScrollPage._metronome_pulse_info("9/8"), (3, 1.5))
        self.assertEqual(AutoScrollPage._metronome_pulse_info("12/8"), (4, 1.5))
        self.assertEqual(AutoScrollPage._metronome_pulse_info("3/8"), (3, 0.5))

    def test_measures_per_line_combo_and_clickable_speaker_sync(self):
        """驗證樂譜設定之每行小節數 (自動 / 3~10 / 原版) 與音符狀態列可點擊喇叭圖案雙向同步靜音。"""
        from PyQt6.QtGui import QPixmap, QColor
        from src.core.score_analyzer import ScoreAnalysis, PageAnalysis, StaffInfo, MeasureInfo, NoteEvent
        from src.core.pdf_reflow import PDFScoreReflow

        # 驗證下拉選單包含自動、3~10 小節與原版
        datas = [
            self.page.measures_per_line_combo.itemData(i)
            for i in range(self.page.measures_per_line_combo.count())
        ]
        self.assertIn("auto", datas)
        self.assertIn("orig", datas)
        for n_m in range(3, 11):
            self.assertIn(str(n_m), datas)

        # 建立 1 頁 2 系統（每系統 4 小節、雙手共 8 小節）之合成譜測試 PDFScoreReflow 與雙向喇叭靜音
        pm = QPixmap(800, 1200)
        pm.fill(QColor(255, 255, 255))
        pa = PageAnalysis(page_index=0, width=800, height=1200, skew_angle=0.0, is_grand_staff=True)
        all_evs = []
        m_num = 0
        cur_b = 0.0
        for sys_i in range(2):
            y_rh = 0.15 + sys_i * 0.40
            y_lh = y_rh + 0.12
            st_rh = StaffInfo(
                page_index=0, staff_index=sys_i * 2, y_top_norm=y_rh, y_bot_norm=y_rh + 0.08,
                x_left_norm=0.10, x_right_norm=0.92, spacing_norm=0.02, clef="treble",
                system_index=sys_i, paired_staff_index=sys_i * 2 + 1,
                system_staff_indices=[sys_i * 2, sys_i * 2 + 1], part_name="右手 RH", instrument_timbre="鋼琴",
            )
            st_lh = StaffInfo(
                page_index=0, staff_index=sys_i * 2 + 1, y_top_norm=y_lh, y_bot_norm=y_lh + 0.08,
                x_left_norm=0.10, x_right_norm=0.92, spacing_norm=0.02, clef="bass",
                system_index=sys_i, paired_staff_index=sys_i * 2,
                system_staff_indices=[sys_i * 2, sys_i * 2 + 1], part_name="左手 LH", instrument_timbre="鋼琴",
            )
            for k in range(4):
                m_num += 1
                x1, x2 = 0.16 + k * 0.18, 0.16 + (k + 1) * 0.18
                for st_obj, h_tag in ((st_rh, "RH"), (st_lh, "LH")):
                    mi = MeasureInfo(
                        page_index=0, staff_index=st_obj.staff_index, measure_number=m_num,
                        x_start_norm=x1, x_end_norm=x2, y_top_norm=st_obj.y_top_norm, y_bot_norm=st_obj.y_bot_norm,
                        beat_start=cur_b, beat_end=cur_b + 4.0,
                    )
                    ne = NoteEvent(
                        event_index=len(all_evs) + 1, page_index=0, staff_index=st_obj.staff_index,
                        measure_number=m_num, note_index_in_measure=1, notes_in_measure=1,
                        x_norm=(x1 + x2) * 0.5, y_norm=(st_obj.y_top_norm + st_obj.y_bot_norm) * 0.5,
                        beat_offset=cur_b, duration_beats=4.0, midi_note=60, note_name="C4",
                        note_type="全音符", clef=st_obj.clef, hand=h_tag, system_index=sys_i,
                        part_name=st_obj.part_name, instrument_timbre="鋼琴",
                    )
                    mi.notes.append(ne)
                    st_obj.measures.append(mi)
                    pa.events.append(ne)
                    all_evs.append(ne)
                cur_b += 4.0
            pa.staves.extend([st_rh, st_lh])

        ana = ScoreAnalysis(pages=[pa], events=all_evs, total_beats=cur_b, total_measures=8, is_grand_staff=True)

        # 1. 驗證 PDFScoreReflow 固定每行 6 小節（8 小節 -> 第 1 行 6 小節、第 2 行 2 小節）
        reflow_res = PDFScoreReflow.reflow([pm], ana, measures_per_line=6)
        self.assertIsNotNone(reflow_res)
        new_pms, new_ana = reflow_res
        self.assertEqual(len(new_ana.pages[0].staves[0].measures), 6)
        self.assertEqual(len(new_ana.pages[0].staves[2].measures), 2)
        self.assertEqual(len(new_ana.events), len(all_evs))

        # 2. 驗證音符狀態列可點擊喇叭圖案與樂譜設定 CheckBox 雙向同步
        self.page._analysis = ana
        self.page._rebuild_part_mixer_ui()
        self.assertIn("右手 RH", self.page._part_status_rows)
        self.assertIn("左手 LH", self.page._part_status_rows)
        rh_btn, _ = self.page._part_status_rows["右手 RH"]
        rh_chk = self.page._part_checkboxes["右手 RH"]
        self.assertEqual(rh_btn.text(), "🔊")
        self.assertTrue(rh_chk.isChecked())

        # 點擊喇叭靜音 -> 喇叭變 🔇、CheckBox 同步取消勾選、_part_enabled 變 False
        rh_btn.click()
        self.assertEqual(rh_btn.text(), "🔇")
        self.assertFalse(rh_chk.isChecked())
        self.assertFalse(self.page._part_enabled["右手 RH"])

        # 再從樂譜設定 CheckBox 重新勾選 -> 喇叭同步恢復 🔊
        rh_chk.setChecked(True)
        self.assertEqual(rh_btn.text(), "🔊")
        self.assertTrue(self.page._part_enabled["右手 RH"])

    def test_print_score_and_dominant_ensemble_part_unification(self):
        """驗證檔案選單列印功能 (render_pages_to_printer) 與多頁總譜防呆不產生雜散聲部。"""
        import os, tempfile
        from PyQt6.QtGui import QPixmap, QColor
        from PyQt6.QtPrintSupport import QPrinter
        from src.core.score_analyzer import ScoreAnalysis, PageAnalysis, StaffInfo
        from src.core.expression_utils import unify_score_part_names

        # 1. 驗證主編制防呆：3 個系統為 5 行管樂五重奏，第 4 個系統偶發斷成 2 行未標示樂器 -> 不應多出「伴奏/左手」雜散聲部
        names5 = [("Oboe I.", "雙簧管", "treble"), ("Oboe II.", "雙簧管", "treble"), ("Corni in F.", "法國號", "treble"), ("Fagotto I.", "低音管", "bass"), ("Fagotto II.", "低音管", "bass")]
        p0 = PageAnalysis(page_index=0, width=800, height=1200, skew_angle=0.0, is_grand_staff=True)
        idx = 0
        for s_k in range(3):
            g_ids = list(range(idx, idx + 5))
            for pos, (nm, imb, cl) in enumerate(names5):
                p0.staves.append(StaffInfo(
                    page_index=0, staff_index=idx, y_top_norm=0.1, y_bot_norm=0.15,
                    x_left_norm=0.1, x_right_norm=0.9, spacing_norm=0.01, clef=cl,
                    system_index=s_k, system_staff_indices=g_ids,
                    part_name=nm if s_k == 0 else "", instrument_timbre=imb if s_k == 0 else "",
                ))
                idx += 1
        # 第 4 個偶發斷裂 2 行系統（無樂器標示）
        g_broken = [idx, idx + 1]
        for pos, cl in enumerate(("treble", "bass")):
            p0.staves.append(StaffInfo(
                page_index=0, staff_index=idx, y_top_norm=0.8, y_bot_norm=0.85,
                x_left_norm=0.1, x_right_norm=0.9, spacing_norm=0.01, clef=cl,
                system_index=3, system_staff_indices=g_broken, part_name="", instrument_timbre="",
            ))
            idx += 1

        ana = ScoreAnalysis(pages=[p0], is_grand_staff=True)
        unify_score_part_names(ana)
        distinct_parts = {st.part_name for st in p0.staves}
        self.assertEqual(distinct_parts, {"Oboe I.", "Oboe II.", "Corni in F.", "Fagotto I.", "Fagotto II."})

        # 2. 驗證 render_pages_to_printer 可將多頁高解析度樂譜繪製輸出為 PDF（含頁碼範圍）
        pms = []
        for col in (QColor(255, 255, 255), QColor(248, 250, 252), QColor(241, 245, 249)):
            pm = QPixmap(600, 840)
            pm.fill(col)
            pms.append(pm)
        self.page._raw_pixmaps = list(pms)
        self.page._enhanced_pixmaps = list(pms)

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
            pdf_out = tf.name
        try:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(pdf_out)
            printer.setPrintRange(QPrinter.PrintRange.PageRange)
            printer.setFromTo(1, 2)
            n_printed = self.page.render_pages_to_printer(printer)
            self.assertEqual(n_printed, 2)
            self.assertTrue(os.path.exists(pdf_out) and os.path.getsize(pdf_out) > 1000)
        finally:
            if os.path.exists(pdf_out):
                os.remove(pdf_out)


if __name__ == "__main__":
    unittest.main()
