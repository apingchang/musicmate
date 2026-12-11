"""測試鋼琴雙手大譜表、300 DPI PDF 高清渲染、調號/低音譜號與 MuseScore 全格式支援 (MusicXML / MSCZ / MIDI / PDF)"""

import os
import tempfile
import unittest
import zipfile

import cv2
import mido
import numpy as np
from PyQt6.QtWidgets import QApplication

from src.core.score_analyzer import ScoreAnalyzer
from src.core.symbolic_score_loader import SymbolicScoreLoader
from src.ui.auto_scroll_page import AutoScrollPage

_app = QApplication.instance() or QApplication([])


class TestGrandStaffAndSymbolicFormats(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_clean_digital_pdf_detection_and_300dpi_render(self):
        """驗證純白向量 PDF 以 300 DPI 清晰渲染且自動跳過翻拍去底色濾鏡"""
        import fitz

        pdf_path = os.path.join(self.tmpdir.name, "clean_vector.pdf")
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)  # A4 72 DPI pt
        page.insert_text((72, 100), "Sonate No. 14, Moonlight", fontsize=22)
        for i in range(5):
            y = 180 + i * 10
            page.draw_line((72, y), (520, y), color=(0, 0, 0), width=0.8)
        doc.save(pdf_path)
        doc.close()

        ui = AutoScrollPage()
        ok = ui.load_file(pdf_path)
        self.assertTrue(ok)
        self.assertEqual(len(ui._raw_pixmaps), 1)
        # 595 pt @ 300 DPI ≈ 2479 px（遠高於舊版 150 DPI 的 1240 px）
        self.assertGreaterEqual(ui._raw_pixmaps[0].width(), 2200)
        self.assertTrue(ScoreAnalyzer.is_clean_digital_page(ui._raw_rgb_pages[0]))
        # 純白向量 PDF 的增強圖層應直接沿用原抗鋸齒 QPixmap
        self.assertIs(ui._enhanced_pixmaps[0], ui._raw_pixmaps[0])

    def test_musicxml_grand_staff_moonlight_4_sharps(self):
        """驗證 MusicXML (.musicxml) 完整解析 4 個升記號 (C# minor)、雙手大譜表與同拍和弦"""
        xml_path = os.path.join(self.tmpdir.name, "moonlight_m1.musicxml")
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <work><work-title>Moonlight Sonata</work-title></work>
  <part-list>
    <score-part id="P1"><part-name>Piano RH</part-name></score-part>
    <score-part id="P2"><part-name>Piano LH</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>6</divisions>
        <key><fifths>4</fifths></key>
        <time><beats>4</beats><beat-type>4</beat-type></time>
        <clef><sign>G</sign><line>2</line></clef>
      </attributes>
      <direction><sound tempo="56"/></direction>
      <note><pitch><step>G</step><alter>1</alter><octave>3</octave></pitch><duration>2</duration><type>eighth</type></note>
      <note><pitch><step>C</step><alter>1</alter><octave>4</octave></pitch><duration>2</duration><type>eighth</type></note>
      <note><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration><type>eighth</type></note>
    </measure>
  </part>
  <part id="P2">
    <measure number="1">
      <attributes>
        <divisions>6</divisions>
        <key><fifths>4</fifths></key>
        <time><beats>4</beats><beat-type>4</beat-type></time>
        <clef><sign>F</sign><line>4</line></clef>
      </attributes>
      <note><pitch><step>C</step><alter>1</alter><octave>2</octave></pitch><duration>24</duration><type>whole</type></note>
      <note><chord/><pitch><step>C</step><alter>1</alter><octave>3</octave></pitch><duration>24</duration><type>whole</type></note>
    </measure>
  </part>
</score-partwise>
"""
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        pages, analysis = SymbolicScoreLoader.load(xml_path)
        self.assertEqual(len(pages), 1)
        self.assertTrue(analysis.is_grand_staff)
        self.assertEqual(analysis.detected_key_fifths, 4)
        self.assertEqual(analysis.detected_time_sig, "4/4")
        self.assertEqual(analysis.detected_bpm, 56)

        # 第 0 拍應同時包含右手 G#3 (MIDI 56) 與左手八度 C#2+C#3 (MIDI 37, 49)
        beat0_events = [e for e in analysis.events if abs(e.beat_offset) < 1e-3]
        self.assertEqual(len(beat0_events), 2)
        rh_ev = [e for e in beat0_events if e.hand == "RH"][0]
        lh_ev = [e for e in beat0_events if e.hand == "LH"][0]
        self.assertEqual(rh_ev.all_midi_notes, [56])
        self.assertEqual(lh_ev.all_midi_notes, [37, 49])
        self.assertIn("C#2", lh_ev.note_name)
        self.assertIn("C#3", lh_ev.note_name)

        # 驗證 UI 可直接載入 MusicXML 並同步拍號與速度
        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(xml_path))
        self.assertEqual(ui._bpm, 56)
        self.assertEqual(ui.time_sig_combo.currentText(), "4/4")

    def test_musescore_mscz_native_loader(self):
        """驗證 MuseScore (.mscz) 壓縮樂譜檔免安裝 MuseScore 即可精準解析雙手與 4♯ 調號"""
        mscz_path = os.path.join(self.tmpdir.name, "moonlight.mscz")
        mscx_xml = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="4.00">
  <Score>
    <metaTag name="workTitle">Moonlight Test</metaTag>
    <metaTag name="composer">Beethoven</metaTag>
    <Staff id="1">
      <Measure>
        <voice>
          <KeySig><concertKey>4</concertKey></KeySig>
          <TimeSig><sigN>2</sigN><sigD>2</sigD></TimeSig>
          <Tempo><tempo>1.0</tempo></Tempo>
          <Chord><durationType>eighth</durationType><Note><pitch>56</pitch></Note></Chord>
          <Chord><durationType>eighth</durationType><Note><pitch>61</pitch></Note></Chord>
          <Chord><durationType>eighth</durationType><Note><pitch>64</pitch></Note></Chord>
        </voice>
      </Measure>
    </Staff>
    <Staff id="2">
      <Measure>
        <voice>
          <KeySig><concertKey>4</concertKey></KeySig>
          <TimeSig><sigN>2</sigN><sigD>2</sigD></TimeSig>
          <Chord>
            <durationType>whole</durationType>
            <Note><pitch>37</pitch></Note>
            <Note><pitch>49</pitch></Note>
          </Chord>
        </voice>
      </Measure>
    </Staff>
  </Score>
</museScore>
"""
        with zipfile.ZipFile(mscz_path, "w") as zf:
            zf.writestr("score.mscx", mscx_xml)

        pages, analysis = SymbolicScoreLoader.load(mscz_path)
        self.assertEqual(len(pages), 1)
        self.assertTrue(analysis.is_grand_staff)
        self.assertEqual(analysis.detected_key_fifths, 4)
        self.assertEqual(analysis.detected_time_sig, "2/2")
        self.assertEqual(analysis.detected_bpm, 60)

        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(mscz_path))
        self.assertEqual(ui.time_sig_combo.currentText(), "2/2")
        self.assertEqual(ui._bpm, 60)

    def test_midi_dual_track_piano_loader(self):
        """驗證雙軌鋼琴 MIDI (.mid) 自動拆分為雙手大譜表並同步播放"""
        mid_path = os.path.join(self.tmpdir.name, "piano_duet.mid")
        mid = mido.MidiFile(ticks_per_beat=480)
        tr_rh = mido.MidiTrack()
        tr_rh.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(72), time=0))
        tr_rh.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
        tr_rh.append(mido.MetaMessage("key_signature", key="C#m", time=0))
        for note in (61, 64, 68, 73):
            tr_rh.append(mido.Message("note_on", note=note, velocity=80, time=0))
            tr_rh.append(mido.Message("note_off", note=note, velocity=0, time=480))
        mid.tracks.append(tr_rh)

        tr_lh = mido.MidiTrack()
        tr_lh.append(mido.Message("note_on", note=37, velocity=75, time=0))
        tr_lh.append(mido.Message("note_on", note=49, velocity=75, time=0))
        tr_lh.append(mido.Message("note_off", note=37, velocity=0, time=1920))
        tr_lh.append(mido.Message("note_off", note=49, velocity=0, time=0))
        mid.tracks.append(tr_lh)
        mid.save(mid_path)

        pages, analysis = SymbolicScoreLoader.load(mid_path)
        self.assertEqual(len(pages), 1)
        self.assertTrue(analysis.is_grand_staff)
        self.assertEqual(analysis.detected_key_fifths, 4)
        self.assertEqual(analysis.detected_bpm, 72)
        lh_events = [e for e in analysis.events if e.hand == "LH"]
        self.assertTrue(any(set(e.all_midi_notes) == {37, 49} for e in lh_events))

    def test_key_signature_and_bass_clef_pitch_mapping(self):
        """驗證 4 個升記號 (F#, C#, G#, D#) 在高音譜號與低音譜號之音高換算精準度"""
        sp = 16.0
        y_bot = 200.0
        # 高音譜號：下加一線 C4 (step = -2) 在 4♯ 調號下必為 C#4 (MIDI 61)
        midi_c4s, name_c4s = ScoreAnalyzer._y_to_pitch(y_bot + sp, y_bot, sp, clef="treble", key_fifths=4)
        self.assertEqual((midi_c4s, name_c4s), (61, "C#4"))
        # 高音譜號：第 1 線 E4 (step = 0) 在 4♯ 調號下維持 E4 (MIDI 64)
        midi_e4, name_e4 = ScoreAnalyzer._y_to_pitch(y_bot, y_bot, sp, clef="treble", key_fifths=4)
        self.assertEqual((midi_e4, name_e4), (64, "E4"))
        # 低音譜號：第 2 間 C3 (step = 3) 在 4♯ 調號下必為 C#3 (MIDI 49)
        midi_c3s, name_c3s = ScoreAnalyzer._y_to_pitch(y_bot - 1.5 * sp, y_bot, sp, clef="bass", key_fifths=4)
        self.assertEqual((midi_c3s, name_c3s), (49, "C#3"))

    def test_image_omr_grand_staff_pairing(self):
        """驗證影像 OMR 偵測到左端貫穿兩行的鋼琴大譜表時，自動配對為雙手系統並將下行切換為低音譜號"""
        w, h = 1400, 420
        img = np.full((h, w, 3), 255, dtype=np.uint8)
        sp = 14
        y_rh_top, y_lh_top = 80, 230
        y_rh_bot = y_rh_top + 4 * sp
        y_lh_bot = y_lh_top + 4 * sp
        xl, xr = 90, 1280
        for i in range(5):
            cv2.line(img, (xl, y_rh_top + i * sp), (xr, y_rh_top + i * sp), (25, 25, 25), 2)
            cv2.line(img, (xl, y_lh_top + i * sp), (xr, y_lh_top + i * sp), (25, 25, 25), 2)
        # 左端貫穿雙行的系統直線 + 右端貫穿雙行的小節線
        cv2.line(img, (xl, y_rh_top), (xl, y_lh_bot), (20, 20, 20), 3)
        cv2.line(img, (xr, y_rh_top), (xr, y_lh_bot), (20, 20, 20), 2)
        # 右手 E5 + 左手 C3
        cv2.ellipse(img, (420, int(y_rh_bot - 3.5 * sp)), (8, 6), -18, 0, 360, (15, 15, 15), -1)
        cv2.line(img, (413, int(y_rh_bot - 3.5 * sp)), (413, y_rh_bot + 10), (15, 15, 15), 2)
        cv2.ellipse(img, (420, int(y_lh_bot - 1.5 * sp)), (8, 6), -18, 0, 360, (15, 15, 15), -1)
        cv2.line(img, (413, int(y_lh_bot - 1.5 * sp)), (413, y_lh_bot + 16), (15, 15, 15), 2)

        an = ScoreAnalyzer()
        res = an.analyze_pages([img], beats_per_measure=4.0)
        self.assertTrue(res.is_grand_staff)
        self.assertEqual(len(res.pages[0].staves), 2)
        self.assertEqual(res.pages[0].staves[0].clef, "treble")
        self.assertEqual(res.pages[0].staves[1].clef, "bass")
        self.assertEqual(res.pages[0].staves[0].paired_staff_index, 1)
        self.assertEqual(res.pages[0].staves[1].paired_staff_index, 0)
        lh_notes = [e for e in res.events if e.hand == "LH" and not e.is_rest]
        self.assertTrue(len(lh_notes) >= 1)
        self.assertEqual(lh_notes[0].note_name, "C3")

    def test_pdf_vector_per_measure_segmented_staff_lines(self):
        """驗證 MuseScore PDF 逐小節分段繪製的五線譜線（每小節 < 0.35*pw）能完整串接為整行不漏任何小節"""
        from src.core.pdf_vector_analyzer import PDFVectorAnalyzer

        pw, ph = 595.0, 842.0
        # 模擬 3 小節分段繪製的雙手大譜表（每小節寬度 165pt ≈ 0.27*pw < 0.35*pw）
        h_segs = []
        m_edges = (50.0, 215.0, 380.0, 545.0)
        for y_base in (140.0, 220.0):
            for k in range(5):
                yk = y_base + k * 6.0
                for mi in range(3):
                    h_segs.append((yk, m_edges[mi], m_edges[mi + 1]))

        staves = PDFVectorAnalyzer._group_staff_lines(h_segs, pw, ph)
        self.assertEqual(len(staves), 2)
        self.assertAlmostEqual(staves[0].x_left, 50.0, delta=1.0)
        self.assertAlmostEqual(staves[0].x_right, 545.0, delta=1.0)
        self.assertAlmostEqual(staves[1].x_left, 50.0, delta=1.0)
        self.assertAlmostEqual(staves[1].x_right, 545.0, delta=1.0)

    def test_playhead_monotonic_across_partial_rests_in_measure(self):
        """驗證小節內含部分拍休止符（如四分休止 + 四分休止 + 二分音符）時，紅色游標嚴格由左向右按節拍前進、絕不來回跳動"""
        xml_path = os.path.join(self.tmpdir.name, "partial_rests.musicxml")
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>4</divisions>
        <time><beats>4</beats><beat-type>4</beat-type></time>
        <clef><sign>G</sign><line>2</line></clef>
      </attributes>
      <note><rest/><duration>4</duration><type>quarter</type></note>
      <note><rest/><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>C</step><octave>5</octave></pitch><duration>8</duration><type>half</type></note>
    </measure>
  </part>
</score-partwise>
"""
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(xml_path))
        ui._is_playing = True
        xs = []
        for step in range(40):
            ui._current_beat = step * 0.1
            ui._sync_playhead_visual(scroll_to_staff=False)
            cx = ui.score_view.page_labels[0]._cursor_x_norm
            self.assertIsNotNone(cx)
            xs.append(cx)
        # 驗證整個小節內 cursor_x 嚴格單調遞增（絕不回彈！）
        for a, b in zip(xs, xs[1:]):
            self.assertGreaterEqual(b, a - 1e-6)

    def test_pdf_vector_long_ledger_stem_not_barline(self):
        """驗證 M3 左手低音 A1+A2 長符幹與 M13 右手底線 E4 向上符幹絕不被誤判為小節線（不把 M13 拆成 M13+M14）"""
        from src.core.pdf_vector_analyzer import PDFVectorAnalyzer, _VecStaff, _Glyph

        rh = _VecStaff(y_lines=[100.0, 106.0, 112.0, 118.0, 124.0], x_left=50.0, x_right=540.0, sp=6.0, header_end_x=110.0)
        lh = _VecStaff(y_lines=[170.0, 176.0, 182.0, 188.0, 194.0], x_left=50.0, x_right=540.0, sp=6.0, header_end_x=110.0)
        # M13 右手底線 E4 (y=124.0) 向上符幹：vy1=124.0, vy0=102.0（距頂線僅 0.33*sp，舊版 <=0.45*sp 會誤判為小節線！）
        e4_head = _Glyph(code=0xE0A4, x=505.0, y=124.0, x0=501.5, y0=121.0, x1=508.5, y1=127.0)
        v_segs = [
            (280.0, 100.0, 194.0),  # 真實跨雙行小節線
            (310.0, 170.0, 216.0),  # M3 左手 A1+A2 長符幹（突出底線 3.6*sp）
            (508.5, 102.0, 124.0),  # M13 右手底線 E4 向上符幹（貼附於符頭右緣 x1=508.5）
            (540.0, 100.0, 194.0),  # 行尾貫穿小節線
        ]
        PDFVectorAnalyzer._find_staff_barlines(
            rh, v_segs, sys_top=100.0, sys_bot=194.0, is_multi_staff=True, noteheads=[e4_head]
        )
        PDFVectorAnalyzer._find_staff_barlines(
            lh, v_segs, sys_top=100.0, sys_bot=194.0, is_multi_staff=True, noteheads=[e4_head]
        )
        self.assertEqual(rh.barlines_x, [280.0, 540.0])
        self.assertEqual(lh.barlines_x, [280.0, 540.0])

        # 即使在單行獨奏譜（is_multi_staff=False），貼附於 E4 符頭右緣的長符幹（甚至等高 100..124）也絕不誤判為小節線
        solo_segs = [
            (280.0, 100.0, 124.0),  # 真實單行小節線
            (508.5, 100.0, 124.0),  # 緊貼 E4 符頭右緣的長符幹
            (540.0, 100.0, 124.0),  # 行尾小節線
        ]
        PDFVectorAnalyzer._find_staff_barlines(rh, solo_segs, is_multi_staff=False, noteheads=[e4_head])
        self.assertEqual(rh.barlines_x, [280.0, 540.0])

    def test_click_seek_during_playback_no_past_note_burst(self):
        """驗證播放中滑鼠點擊跳轉至後方小節時，只會觸發目標拍點音符，絕不一次爆播前面全部舊音導致破音"""
        xml_path = os.path.join(self.tmpdir.name, "seek_burst.musicxml")
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>E</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>F</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
    </measure>
    <measure number="2">
      <note><pitch><step>G</step><octave>5</octave></pitch><duration>8</duration><type>half</type></note>
      <note><pitch><step>A</step><octave>5</octave></pitch><duration>8</duration><type>half</type></note>
    </measure>
  </part>
</score-partwise>
"""
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(xml_path))
        played = []
        ui._synth.play_note = lambda m, duration_sec=0.35, volume_scale=1.0, timbre=None: played.append(m)
        ui._synth.play_chord = lambda ms, duration_sec=0.35, volume_scale=1.0, timbre=None: played.extend(ms)
        ui._is_playing = True
        ui._last_played_event_idx = 0

        # 點擊第 2 小節最後一顆音 (A5 = MIDI 81)
        target_ev = ui._analysis.events[-1]
        ui._on_score_clicked(target_ev.page_index, target_ev.x_norm, target_ev.y_norm)
        # 只能觸發目標音 A5 (81)，絕不可重播前面的 C5/D5/E5/F5/G5！
        self.assertEqual(played, [81])

        # 驗證單行獨奏譜亦顯示聲部發聲 CheckBox，取消勾選即靜音（供獨奏自動翻頁使用）
        self.assertFalse(ui.part_mixer_bar.isHidden())
        self.assertEqual(len(ui._part_checkboxes), 1)
        solo_chk = next(iter(ui._part_checkboxes.values()))
        solo_chk.setChecked(False)
        played.clear()
        ui._last_played_event_idx = -1
        ui._current_beat = 0.0
        ui._sync_playhead_visual(scroll_to_staff=False)
        self.assertEqual(played, [])

    def test_multi_instrument_ensemble_3_parts_and_multiline_status(self):
        """驗證多種樂器重奏總譜（長笛 + 小提琴 + 大提琴 3 聲部）完整解析、對應各自音色並於狀態列顯示 3 行"""
        xml_path = os.path.join(self.tmpdir.name, "trio.musicxml")
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <work><work-title>Chamber Trio</work-title></work>
  <part-list>
    <score-part id="P1"><part-name>Flute</part-name></score-part>
    <score-part id="P2"><part-name>Violin</part-name></score-part>
    <score-part id="P3"><part-name>Cello</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>C</step><octave>6</octave></pitch><duration>16</duration><type>whole</type></note>
    </measure>
  </part>
  <part id="P2">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>E</step><octave>5</octave></pitch><duration>16</duration><type>whole</type></note>
    </measure>
  </part>
  <part id="P3">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>F</sign><line>4</line></clef></attributes>
      <note><pitch><step>C</step><octave>3</octave></pitch><duration>16</duration><type>whole</type></note>
    </measure>
  </part>
</score-partwise>
"""
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(xml_path))
        staves = ui._analysis.pages[0].staves
        self.assertEqual(len(staves), 3)
        self.assertEqual([s.instrument_timbre for s in staves], ["長笛", "小提琴", "大提琴"])
        self.assertEqual(staves[0].system_staff_indices, [0, 1, 2])
        # 狀態列應依樂器數量自動顯示 3 行
        lines = [ln for ln in ui.note_detail_label.text().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 3)
        self.assertIn("Flute", lines[0])
        self.assertIn("Violin", lines[1])
        self.assertIn("Cello", lines[2])

        # 驗證各聲部 CheckBox 發聲開關：取消勾選 Flute 後，播放時只會發出 Violin (76) 與 Cello (48) 伴奏
        self.assertEqual(list(ui._part_checkboxes.keys()), ["Flute", "Violin", "Cello"])
        self.assertFalse(ui.part_mixer_bar.isHidden())
        ui._part_checkboxes["Flute"].setChecked(False)
        self.assertIn("靜音", ui.note_detail_label.text().splitlines()[0])

        played = []
        ui._synth.play_note = lambda m, duration_sec=0.35, volume_scale=1.0, timbre=None: played.append((m, timbre))
        ui._synth.play_chord = lambda ms, duration_sec=0.35, volume_scale=1.0, timbre=None: played.extend((m, timbre) for m in ms)
        ui._is_playing = True
        ui._last_played_event_idx = -1
        ui._current_beat = 0.0
        ui._sync_playhead_visual(scroll_to_staff=False)
        self.assertEqual([m for m, _ in played], [76, 48])
        self.assertEqual([t for _, t in played], ["小提琴", "大提琴"])

    def test_viola_violin_default_piano_rh_override_and_ensemble_timbres(self):
        """驗證：
        1. 中提琴 (Viola) 納入音色選單，程式啟動預設樂器為「小提琴」
        2. 鋼琴雙手譜預設選「鋼琴」，切換右上角為其他樂器時右手跟隨所選、左手保持「鋼琴」
        3. 多聲部重奏（含中提琴）一律依樂譜聲部樂器發聲，不受右上角選單影響
        """
        from src.core.note_synth import NoteSynthesizer

        # 1. 中提琴存在且啟動預設為小提琴
        self.assertIn("中提琴", NoteSynthesizer.TIMBRES)
        ui = AutoScrollPage()
        self.assertEqual(ui.timbre_combo.currentText(), "小提琴")
        self.assertEqual(ui._synth.timbre, "violin")

        # 2. 鋼琴雙手譜：載入後自動設為鋼琴；切換右上角為長笛時，RH 跟隨長笛 (timbre=None)、LH 保持鋼琴
        piano_xml = os.path.join(self.tmpdir.name, "piano_timbre_test.musicxml")
        with open(piano_xml, "w", encoding="utf-8") as f:
            f.write("""<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>4</divisions><staves>2</staves>
        <time><beats>4</beats><beat-type>4</beat-type></time>
        <clef number="1"><sign>G</sign><line>2</line></clef>
        <clef number="2"><sign>F</sign><line>4</line></clef>
      </attributes>
      <note><pitch><step>E</step><octave>5</octave></pitch><duration>16</duration><type>whole</type><staff>1</staff></note>
      <backup><duration>16</duration></backup>
      <note><pitch><step>C</step><octave>3</octave></pitch><duration>16</duration><type>whole</type><staff>2</staff></note>
    </measure>
  </part>
</score-partwise>
""")
        self.assertTrue(ui.load_file(piano_xml))
        self.assertTrue(ui._is_piano_grand_staff())
        self.assertEqual(ui.timbre_combo.currentText(), "鋼琴")

        # 切換右上角樂器為「長笛」
        ui.timbre_combo.setCurrentText("長笛")
        self.assertEqual(ui._synth.timbre, "flute")
        played_piano = []
        ui._synth.play_note = lambda m, duration_sec=0.35, volume_scale=1.0, timbre=None: played_piano.append((m, timbre or ui._synth.timbre))
        ui._synth.play_chord = lambda ms, duration_sec=0.35, volume_scale=1.0, timbre=None: played_piano.extend((m, timbre or ui._synth.timbre) for m in ms)
        ui._is_playing = True
        ui._last_played_event_idx = -1
        ui._current_beat = 0.0
        ui._sync_playhead_visual(scroll_to_staff=False)
        # 右手 E5 (76) 走使用者選的 flute，左手 C3 (48) 保持「鋼琴」
        self.assertEqual(played_piano, [(76, "flute"), (48, "鋼琴")])

        # 3. 弦樂三重奏（小提琴 + 中提琴 + 大提琴）：即使右上角選「小號」，發聲仍各自為小提琴 / 中提琴 / 大提琴
        quartet_xml = os.path.join(self.tmpdir.name, "strings_viola.musicxml")
        with open(quartet_xml, "w", encoding="utf-8") as f:
            f.write("""<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list>
    <score-part id="P1"><part-name>小提琴</part-name></score-part>
    <score-part id="P2"><part-name>中提琴</part-name></score-part>
    <score-part id="P3"><part-name>大提琴</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>A</step><octave>5</octave></pitch><duration>16</duration><type>whole</type></note>
    </measure>
  </part>
  <part id="P2">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>C</sign><line>3</line></clef></attributes>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>16</duration><type>whole</type></note>
    </measure>
  </part>
  <part id="P3">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>F</sign><line>4</line></clef></attributes>
      <note><pitch><step>C</step><octave>3</octave></pitch><duration>16</duration><type>whole</type></note>
    </measure>
  </part>
</score-partwise>
""")
        ui2 = AutoScrollPage()
        self.assertTrue(ui2.load_file(quartet_xml))
        self.assertFalse(ui2._is_piano_grand_staff())
        ui2.timbre_combo.setCurrentText("小號")
        played_ens = []
        ui2._synth.play_note = lambda m, duration_sec=0.35, volume_scale=1.0, timbre=None: played_ens.append((m, timbre))
        ui2._synth.play_chord = lambda ms, duration_sec=0.35, volume_scale=1.0, timbre=None: played_ens.extend((m, timbre) for m in ms)
        ui2._is_playing = True
        ui2._last_played_event_idx = -1
        ui2._current_beat = 0.0
        ui2._sync_playhead_visual(scroll_to_staff=False)
        self.assertEqual([t for _, t in played_ens], ["小提琴", "中提琴", "大提琴"])
        # 驗證中提琴聲部譜號已正確識別為 alto
        self.assertEqual(ui2._analysis.pages[0].staves[1].clef, "alto")

    def test_ensemble_3_4_repeats_alto_clef_and_window_cleanup(self):
        """驗證全面檢視修復項目：
        1. 3/4 拍 4 聲部弦樂四重奏含反覆記號 (||: M1..M2 :||) 載入與切換反覆時，4 聲部嚴格同步合奏絕不拆成接力獨奏
        2. 中音譜號 (Alto Clef) 音階位置與向量 PDF C4 音高換算、樂器縮寫辨識
        3. 節拍器叮叮提示音不覆蓋原音色、MainWindow 關閉時清理各分頁背景資源
        """
        from src.core.symbolic_score_loader import midi_to_staff_step
        from src.core.pdf_vector_analyzer import _step_to_pitch, _guess_pdf_part_timbre
        from src.core.metronome import Metronome
        from src.ui.main_window import MainWindow

        # 1. 中音譜號：中央 C (MIDI 60) 必位於第 3 線 (step == 4)
        step_c4, acc_c4 = midi_to_staff_step(60, "alto", 0)
        self.assertEqual((step_c4, acc_c4), (4, 0))
        self.assertEqual(_step_to_pitch(4, "alto", 0), (60, "C4"))
        self.assertEqual(_guess_pdf_part_timbre("Vla.", "alto"), "中提琴")
        self.assertEqual(_guess_pdf_part_timbre("Vc.", "bass"), "大提琴")
        self.assertEqual(_guess_pdf_part_timbre("Vln. I", "treble"), "小提琴")

        # 2. 3/4 拍 4 聲部四重奏 + M1~M2 反覆記號
        q_xml = os.path.join(self.tmpdir.name, "quartet_3_4_repeat.musicxml")
        with open(q_xml, "w", encoding="utf-8") as f:
            f.write("""<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list>
    <score-part id="P1"><part-name>Violin 1</part-name></score-part>
    <score-part id="P2"><part-name>Violin 2</part-name></score-part>
    <score-part id="P3"><part-name>Viola</part-name></score-part>
    <score-part id="P4"><part-name>Cello</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1"><barline location="left"><repeat direction="forward"/></barline>
      <attributes><divisions>4</divisions><time><beats>3</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>G</step><octave>5</octave></pitch><duration>12</duration><type>half</type><dot/></note></measure>
    <measure number="2"><note><pitch><step>E</step><octave>5</octave></pitch><duration>12</duration><type>half</type><dot/></note>
      <barline location="right"><repeat direction="backward"/></barline></measure>
  </part>
  <part id="P2">
    <measure number="1"><attributes><divisions>4</divisions><time><beats>3</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>B</step><octave>4</octave></pitch><duration>12</duration><type>half</type><dot/></note></measure>
    <measure number="2"><note><pitch><step>C</step><octave>5</octave></pitch><duration>12</duration><type>half</type><dot/></note></measure>
  </part>
  <part id="P3">
    <measure number="1"><attributes><divisions>4</divisions><time><beats>3</beats><beat-type>4</beat-type></time><clef><sign>C</sign><line>3</line></clef></attributes>
      <note><pitch><step>D</step><octave>4</octave></pitch><duration>12</duration><type>half</type><dot/></note></measure>
    <measure number="2"><note><pitch><step>G</step><octave>4</octave></pitch><duration>12</duration><type>half</type><dot/></note></measure>
  </part>
  <part id="P4">
    <measure number="1"><attributes><divisions>4</divisions><time><beats>3</beats><beat-type>4</beat-type></time><clef><sign>F</sign><line>4</line></clef></attributes>
      <note><pitch><step>G</step><octave>2</octave></pitch><duration>12</duration><type>half</type><dot/></note></measure>
    <measure number="2"><note><pitch><step>C</step><octave>3</octave></pitch><duration>12</duration><type>half</type><dot/></note></measure>
  </part>
</score-partwise>
""")
        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(q_xml))
        self.assertEqual(ui.time_sig_combo.currentText(), "3/4")
        # 2 小節 * 3 拍 * 2 遍（啟用反覆）= 12.0 拍（若誤拆成接力獨奏會變成 24 或 48 拍！）
        self.assertAlmostEqual(ui._analysis.total_beats, 12.0, places=2)
        b0_evs = [e for e in ui._analysis.events if abs(e.beat_offset - 0.0) < 1e-4]
        self.assertEqual(len(b0_evs), 4)

        # 關閉反覆記號：總拍數縮為 6.0 拍，且第 0 拍仍有全部 4 個聲部同步合奏！
        ui.repeat_chk.setChecked(False)
        self.assertAlmostEqual(ui._analysis.total_beats, 6.0, places=2)
        b0_evs_single = [e for e in ui._analysis.events if abs(e.beat_offset - 0.0) < 1e-4]
        self.assertEqual(len(b0_evs_single), 4)

        # 3. 節拍器提示音不覆蓋原音色 & MainWindow 關閉清理
        metro = Metronome()
        metro.set_sound(1)  # 木魚
        metro.play_bell_chime()
        self.assertEqual(metro._sound, 1)

        mw = MainWindow()
        mw._cleanup_all_pages()
        self.assertFalse(mw.tuner_page.meter_widget._anim_timer.isActive())

    def test_pdf_vector_cross_staff_triplets_and_rests_m5_m9_m10(self):
        """驗證月光奏鳴曲 M5/M9/M10 類型（單手開頭休止 + 雙手交錯跨行三連音 + 附點八分配十六分音符）：
        雙手共用統一水平欄位時間軸，絕不因右手開頭休止而提前搶拍在 beat 0 發聲！
        """
        from src.core.pdf_vector_analyzer import PDFVectorAnalyzer, _VecStaff, _Glyph
        from src.core.score_analyzer import StaffInfo

        rh = _VecStaff(y_lines=[100.0, 105.0, 110.0, 115.0, 120.0], x_left=40.0, x_right=560.0, sp=5.0, clef="treble", key_fifths=4, header_end_x=80.0)
        lh = _VecStaff(y_lines=[160.0, 165.0, 170.0, 175.0, 180.0], x_left=40.0, x_right=560.0, sp=5.0, clef="bass", key_fifths=4, header_end_x=80.0)
        s_infos = [
            StaffInfo(0, 0, 100 / 800, 120 / 800, 40 / 600, 560 / 600, 5 / 800, part_name="右手 RH", instrument_timbre="鋼琴"),
            StaffInfo(0, 1, 160 / 800, 180 / 800, 40 / 600, 560 / 600, 5 / 800, part_name="左手 LH", instrument_timbre="鋼琴"),
        ]

        # 模擬 M5：12 個三連音 (x = 256 + 12*k) + 第 13 欄十六分音符 (x = 396)
        # 左手負責拍點 0, 1, 2, 3, 6, 9；右手開頭二分休止，從拍點 4 (1.33 拍) 才進入，並在拍點 9 (3.00 拍) 有附點八分音符 + 3.75 拍十六分音符！
        rh_glyphs = [
            _Glyph(0xE101, 256.5, 108.0, 253.0, 106.0, 260.0, 110.0),  # 開頭二分休止
            _Glyph(0xE12D, 304.0, 125.0, 301.0, 123.0, 307.0, 127.0),  # col 4 -> 1.33 拍
            _Glyph(0xE12D, 316.0, 120.0, 313.0, 118.0, 319.0, 122.0),  # col 5 -> 1.67 拍
            _Glyph(0xE107, 327.5, 110.0, 325.0, 105.0, 330.0, 115.0),  # 四分休止
            _Glyph(0xE12D, 340.0, 125.0, 337.0, 123.0, 343.0, 127.0),  # col 7 -> 2.33 拍
            _Glyph(0xE12D, 352.0, 120.0, 349.0, 118.0, 355.0, 122.0),  # col 8 -> 2.67 拍
            _Glyph(0xE12D, 364.0, 115.0, 361.0, 113.0, 367.0, 117.0),  # col 9 -> 3.00 拍 G#4 (帶附點)
            _Glyph(0xE127, 370.0, 114.0, 369.0, 113.0, 371.0, 115.0),  # 附點
            _Glyph(0xE12D, 376.0, 125.0, 373.0, 123.0, 379.0, 127.0),  # col 10 -> 3.33 拍
            _Glyph(0xE12D, 388.0, 120.0, 385.0, 118.0, 391.0, 122.0),  # col 11 -> 3.67 拍
            _Glyph(0xE12D, 396.0, 115.0, 393.0, 113.0, 399.0, 117.0),  # col 12 -> 3.75 拍 (16th)
        ]
        lh_glyphs = [
            _Glyph(0xE12B, 256.0, 180.0, 252.0, 178.0, 260.0, 182.0),  # col 0 -> 0.00 拍 全音符
            _Glyph(0xE12D, 256.0, 157.5, 253.0, 155.5, 259.0, 159.5),  # col 0 -> 0.00 拍 G#3
            _Glyph(0xE12D, 268.0, 152.5, 265.0, 150.5, 271.0, 154.5),  # col 1 -> 0.33 拍
            _Glyph(0xE12D, 280.0, 150.0, 277.0, 148.0, 283.0, 152.0),  # col 2 -> 0.67 拍
            _Glyph(0xE12D, 292.0, 157.5, 289.0, 155.5, 295.0, 159.5),  # col 3 -> 1.00 拍
            _Glyph(0xE12D, 328.0, 157.5, 325.0, 155.5, 331.0, 159.5),  # col 6 -> 2.00 拍
            _Glyph(0xE12D, 364.0, 157.5, 361.0, 155.5, 367.0, 159.5),  # col 9 -> 3.00 拍 (與 RH 同步！)
        ]

        _, evs = PDFVectorAnalyzer._build_system_measure_events(
            staves=[rh, lh],
            staff_glyphs=[rh_glyphs, lh_glyphs],
            staff_infos=s_infos,
            grp=[0, 1],
            hand_tags=["RH", "LH"],
            page_index=0,
            measure_number=5,
            mx1=245.0,
            mx2=405.0,
            m_beat_start=16.0,
            beats_per_measure=4.0,
            pw=600.0,
            ph=800.0,
            system_index=0,
        )
        rh_notes = [e for e in evs if e.hand == "RH" and not e.is_rest]
        lh_notes = [e for e in evs if e.hand == "LH" and not e.is_rest]
        # 右手第一顆實音必在 16.0 + 4/3 = 17.333 拍（絕不可搶拍在 16.0！）
        self.assertAlmostEqual(rh_notes[0].beat_offset, 16.0 + 4.0 / 3.0, places=2)
        # 右手第 3 拍附點八分音符 (19.00) 必與左手第 3 拍 (19.00) 完全同步，且時長為 0.75 拍，接著 19.75 拍接十六分音符！
        rh_b3 = next(e for e in rh_notes if abs(e.beat_offset - 19.0) < 0.02)
        lh_b3 = next(e for e in lh_notes if abs(e.beat_offset - 19.0) < 0.02)
        self.assertAlmostEqual(rh_b3.beat_offset, lh_b3.beat_offset, places=3)
        self.assertAlmostEqual(rh_b3.duration_beats, 0.75, places=2)
        self.assertAlmostEqual(rh_notes[-1].beat_offset, 19.75, places=2)

    def test_musical_expressions_dynamics_hairpins_fermata_and_tempo(self):
        """驗證全格式表情記號：義大利速度術語、SMuFL/文字強弱 (pp..ff)、漸強漸弱 (< / > / cresc. / dim.)、SoundFont 力度音色與延長記號 (Fermata) 延時"""
        from unittest.mock import patch
        from src.core.expression_utils import (
            decode_smufl_dynamic_span,
            parse_expression_text,
            parse_tempo_marking,
        )
        from src.core.note_synth import NoteSynthesizer
        from src.ui.auto_scroll_page import AutoScrollPage

        # 1. 驗證月光奏鳴曲開頭術語與 SMuFL 音樂字型解碼
        self.assertEqual(parse_tempo_marking("Adagio sostenuto"), 54)
        self.assertEqual(parse_expression_text("sempre pianissimo e senza sordini"), ("level", "pp"))
        self.assertEqual(decode_smufl_dynamic_span("\ue520\ue520"), "pp")
        self.assertEqual(parse_expression_text("cresc."), ("cresc", "cresc."))
        self.assertEqual(parse_expression_text("dim."), ("dim", "dim."))

        # 2. 驗證 MusicXML 強弱、漸強開口線 (<)、強音 (f)、漸弱 (dim.) 與延長記號 (Fermata)
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <direction placement="above"><direction-type><words font-weight="bold">Adagio sostenuto</words></direction-type></direction>
      <direction placement="below"><direction-type><dynamics><pp/></dynamics></direction-type></direction>
      <direction placement="below"><direction-type><wedge type="crescendo"/></direction-type></direction>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
      <note><pitch><step>D</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
      <note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
      <note><pitch><step>F</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
      <direction placement="below"><direction-type><wedge type="stop"/></direction-type></direction>
    </measure>
    <measure number="2">
      <direction placement="below"><direction-type><dynamics><f/></dynamics></direction-type></direction>
      <note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
      <direction placement="below"><direction-type><words font-style="italic">dim.</words></direction-type></direction>
      <note><pitch><step>F</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
    </measure>
    <measure number="3">
      <note><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><type>whole</type><notations><fermata type="upright"/></notations></note>
    </measure>
  </part>
</score-partwise>"""
        with tempfile.TemporaryDirectory() as td:
            xml_path = os.path.join(td, "expr_test.musicxml")
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(xml_content)
            _, analysis = SymbolicScoreLoader.load(xml_path)
            self.assertEqual(analysis.detected_bpm, 54)
            notes = [e for e in analysis.events if not e.is_rest]
            self.assertEqual(len(notes), 7)
            # M1 四顆音從 pp (0.44) 沿 < 嚴格遞增
            vels_m1 = [n.velocity_scale for n in notes[:4]]
            self.assertAlmostEqual(vels_m1[0], 0.44, places=2)
            self.assertTrue(vels_m1[0] < vels_m1[1] < vels_m1[2] < vels_m1[3] < 1.12)
            self.assertIn("<", notes[1].dynamic_mark)
            # M2 第一音達 f (1.12)，接著 dim. 至 M3 明顯轉弱且最後一音帶延長記號 𝄐
            self.assertAlmostEqual(notes[4].velocity_scale, 1.12, places=2)
            self.assertEqual(notes[4].dynamic_mark, "f")
            self.assertLess(notes[6].velocity_scale, notes[4].velocity_scale - 0.15)
            self.assertIn("延長記號", notes[6].articulation)
            self.assertIn("𝄐", notes[6].dynamic_mark)

            # 3. 驗證 MuseScore (.mscz) 強弱與 HairPin 開口線解析
            mscx_xml = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="4.00">
  <Score>
    <Part><Staff id="1"><defaultClef>G</defaultClef></Staff><trackName>Violin</trackName></Part>
    <Staff id="1">
      <Measure>
        <voice>
          <TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig>
          <Dynamic><subtype>pp</subtype></Dynamic>
          <Spanner type="HairPin"><HairPin><subtype>0</subtype></HairPin><next><location><measures>1</measures></location></next></Spanner>
          <Chord><durationType>half</durationType><Note><pitch>60</pitch></Note></Chord>
          <Chord><durationType>half</durationType><Note><pitch>62</pitch></Note></Chord>
        </voice>
      </Measure>
      <Measure>
        <voice>
          <Spanner type="HairPin"><prev><location><measures>-1</measures></location></prev></Spanner>
          <Dynamic><subtype>ff</subtype></Dynamic>
          <Fermata><subtype>fermataAbove</subtype></Fermata>
          <Chord><durationType>whole</durationType><Note><pitch>64</pitch></Note></Chord>
        </voice>
      </Measure>
    </Staff>
  </Score>
</museScore>"""
            mscz_path = os.path.join(td, "ms_expr.mscz")
            with zipfile.ZipFile(mscz_path, "w") as zf:
                zf.writestr("score.mscx", mscx_xml)
            _, ms_ana = SymbolicScoreLoader.load(mscz_path)
            ms_notes = [e for e in ms_ana.events if not e.is_rest]
            self.assertEqual(len(ms_notes), 3)
            self.assertLess(ms_notes[0].velocity_scale, ms_notes[1].velocity_scale)
            self.assertAlmostEqual(ms_notes[2].velocity_scale, 1.26, places=2)
            self.assertIn("延長記號", ms_notes[2].articulation)

            # 4. 驗證 SoundFont 三段力度音色快取與 AutoScrollPage 即時 Fermata 時間延展 + 力度傳遞
            synth = NoteSynthesizer()
            synth.timbre = "鋼琴"
            wav_soft = synth.synthesize_wave(60, 0.35, midi_vel=70)
            wav_loud = synth.synthesize_wave(60, 0.35, midi_vel=118)
            self.assertEqual(wav_soft.dtype, np.int16)
            self.assertEqual(wav_loud.dtype, np.int16)
            self.assertFalse(np.array_equal(wav_soft, wav_loud))

            page = AutoScrollPage()
            page.load_file(xml_path)
            self.assertEqual(page.bpm_spin.value(), 54)
            # 測試一般拍點推進 vs Fermata 拍點推進 (0.55x 慢速延音)
            import time as _time
            page._is_playing = True
            page._current_beat = 0.2
            with patch.object(page._synth, "play_chord") as mock_chord, patch.object(page._synth, "play_note") as mock_note:
                page._last_tick_time = _time.perf_counter() - 0.05
                page._on_scroll_tick()
                normal_delta = page._current_beat - 0.2
                # 跳至 M3 (beat 8.5) 帶 Fermata 的全音符區間內推進相同 50ms 一格
                page._current_beat = 8.5
                page._last_triggered_idx = len(page._analysis.events)
                page._last_tick_time = _time.perf_counter() - 0.05
                page._on_scroll_tick()
                fermata_delta = page._current_beat - 8.5
                self.assertAlmostEqual(fermata_delta / normal_delta, 0.55, delta=0.04)

                # 驗證觸發發聲時將 velocity_scale 傳入合成器，且狀態列顯示表情標籤
                page._audio_enabled = True
                page._current_beat = 0.05
                page._last_triggered_idx = -1
                page._sync_playhead_visual(False)
                called_scales = [
                    kw.kwargs.get("volume_scale")
                    for kw in (list(mock_chord.call_args_list) + list(mock_note.call_args_list))
                ]
                self.assertTrue(any(s is not None and abs(s - 0.44) < 0.03 for s in called_scales))
                self.assertIn("pp", page.measure_label.text())
            page.cleanup()

    def test_single_instrument_default_violin_and_omr_header_expressions(self):
        """驗證單一樂器預設小提琴規則、多語系樂器標示偵測（含簡體『♭E调中音萨克斯』與『Vio.』）及影像 OMR 強弱與漸強漸弱辨識"""
        from PyQt6.QtCore import Qt, QPointF, QRectF
        from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QBrush
        from src.core.expression_utils import guess_instrument_from_text
        from src.core.score_analyzer import ScoreAnalyzer
        from src.ui.auto_scroll_page import AutoScrollPage

        # 1. 多語系樂器標示辨識（繁簡中文、英文、縮寫）
        lbl_sax, imb_sax = guess_instrument_from_text("♭E调中音萨克斯")
        self.assertEqual(imb_sax, "薩克斯風")
        self.assertIn("薩克斯", lbl_sax)
        self.assertEqual(guess_instrument_from_text("Vio.")[1], "小提琴")
        self.assertEqual(guess_instrument_from_text("单簧管")[1], "豎笛")

        # 2. 合成單行影像樂譜（含左上『♭E调中音萨克斯』與譜下 f / < / mp / dim. / pp），驗證影像 OMR 全表情與樂器標示偵測
        W, H = 1400, 720
        qimg = QImage(W, H, QImage.Format.Format_RGB888)
        qimg.fill(QColor(255, 255, 255))
        p = QPainter(qimg)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QColor(0, 0, 0))
        hdr_f = QFont("Sans Serif", 22)
        hdr_f.setBold(True)
        p.setFont(hdr_f)
        p.drawText(QRectF(40, 35, 360, 46), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "♭E调中音萨克斯")

        sp = 16.0
        for s_row, sy0 in enumerate((160.0, 420.0)):
            p.setPen(QPen(QColor(0, 0, 0), 2.0))
            for k in range(5):
                p.drawLine(QPointF(80.0, sy0 + k * sp), QPointF(1320.0, sy0 + k * sp))
            for bx in (80.0, 480.0, 900.0, 1320.0):
                p.drawLine(QPointF(bx, sy0), QPointF(bx, sy0 + 4 * sp))
            # 畫音符
            p.setBrush(QBrush(QColor(0, 0, 0)))
            for nx in (180.0, 280.0, 380.0, 560.0, 660.0, 760.0, 980.0, 1100.0, 1220.0):
                ny = sy0 + 2.0 * sp
                p.drawEllipse(QPointF(nx, ny), 8.5, 6.2)
                p.drawLine(QPointF(nx + 8.0, ny), QPointF(nx + 8.0, ny - 3.0 * sp))

            dyn_f = QFont("Serif", 22)
            dyn_f.setItalic(True)
            dyn_f.setBold(True)
            p.setFont(dyn_f)
            sy_bot = sy0 + 4.0 * sp
            if s_row == 0:
                p.drawText(QPointF(170.0, sy_bot + sp * 2.4), "f")
                # 漸強開口線 <
                p.setPen(QPen(QColor(0, 0, 0), 2.2))
                p.drawLine(QPointF(540.0, sy_bot + sp * 1.9), QPointF(820.0, sy_bot + sp * 1.3))
                p.drawLine(QPointF(540.0, sy_bot + sp * 1.9), QPointF(820.0, sy_bot + sp * 2.5))
                p.drawText(QPointF(970.0, sy_bot + sp * 2.4), "mp")
            else:
                p.drawText(QPointF(170.0, sy_bot + sp * 2.4), "pp")
                p.setPen(QPen(QColor(0, 0, 0), 2.2))
                # 漸弱開口線 >
                p.drawLine(QPointF(540.0, sy_bot + sp * 1.3), QPointF(820.0, sy_bot + sp * 1.9))
                p.drawLine(QPointF(540.0, sy_bot + sp * 2.5), QPointF(820.0, sy_bot + sp * 1.9))
        p.end()

        with tempfile.TemporaryDirectory() as td:
            img_path = os.path.join(td, "schubert_sax_omr.png")
            qimg.save(img_path)

            # 建立雙手鋼琴譜與無標示單行譜驗證預設樂器切換規則
            piano_xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list>
    <score-part id="P1"><part-name>Piano</part-name></score-part>
    <score-part id="P2"><part-name>Piano</part-name></score-part>
  </part-list>
  <part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes><note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note></measure></part>
  <part id="P2"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>F</sign><line>4</line></clef></attributes><note><pitch><step>C</step><octave>3</octave></pitch><duration>4</duration><type>whole</type></note></measure></part>
</score-partwise>"""
            solo_unlabeled_xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Melody</part-name></score-part></part-list>
  <part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes><note><pitch><step>G</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note></measure></part>
</score-partwise>"""
            p_path = os.path.join(td, "piano.musicxml")
            u_path = os.path.join(td, "unlabeled_solo.musicxml")
            with open(p_path, "w", encoding="utf-8") as f:
                f.write(piano_xml)
            with open(u_path, "w", encoding="utf-8") as f:
                f.write(solo_unlabeled_xml)

            page = AutoScrollPage()
            # (a) 載入雙手鋼琴譜 -> 自動切為「鋼琴」
            page.load_file(p_path)
            self.assertEqual(page.timbre_combo.currentText(), "鋼琴")
            # (b) 接著載入未標示樂器之單行譜 -> 自動重設預設為「小提琴」
            page.load_file(u_path)
            self.assertEqual(page.timbre_combo.currentText(), "小提琴")
            self.assertIn("小提琴", page.status_text.text())
            # (c) 接著載入含左上「♭E调中音萨克斯」與強弱/開口線之圖片樂譜 -> 偵測薩克斯風、顯示樂器說明並辨識 f / < / mp / pp / >
            page.load_file(img_path)
            self.assertEqual(page.timbre_combo.currentText(), "薩克斯風")
            self.assertIn("薩克斯", page.status_text.text())
            raw_labels = [r[4] for r in page._analysis.pages[0].raw_expressions]
            self.assertIn("f", raw_labels)
            self.assertIn("<", raw_labels)
            self.assertIn("mp", raw_labels)
            self.assertIn("pp", raw_labels)
            self.assertIn(">", raw_labels)
            page.cleanup()

    def test_general_omr_bass_clef_key_sig_above_expr_hybrid_pdf_and_maestro(self):
        """驗證三大通用能力：
        1. Finale Maestro / Sibelius Opus 舊版向量音樂字型編碼對應
        2. 混合型 PDF（向量曲線音符退回影像 OMR + 沿用 PDF 原生文字層與向量開口線）
        3. 影像 OMR 單行低音譜號 + 2♯ 調號 + 五線譜上方表情 + 置中副標題樂器辨識
        """
        import fitz
        from PyQt6.QtCore import Qt, QPointF, QRectF
        from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QBrush
        from src.core.expression_utils import decode_smufl_dynamic_span
        from src.core.pdf_vector_analyzer import (
            _ALL_NOTEHEADS,
            _BASS_CLEFS,
            _TREBLE_CLEFS,
        )
        from src.core.score_analyzer import ScoreAnalyzer
        from src.ui.auto_scroll_page import AutoScrollPage

        # 1. 驗證 Finale Maestro / Sibelius Opus 編碼表
        self.assertIn(0xF0CF, _ALL_NOTEHEADS)   # Maestro solid notehead
        self.assertIn(0xF0FA, _ALL_NOTEHEADS)   # Maestro half notehead
        self.assertIn(0xF077, _ALL_NOTEHEADS)   # Maestro whole notehead
        self.assertIn(0xF026, _TREBLE_CLEFS)    # Maestro treble clef
        self.assertIn(0xF03F, _BASS_CLEFS)      # Maestro bass clef
        self.assertEqual(decode_smufl_dynamic_span("\uf070"), "p")
        self.assertEqual(decode_smufl_dynamic_span("\uf0ec"), "ff")

        with tempfile.TemporaryDirectory() as td:
            # 2. 建立混合型 PDF：五線譜與音符為向量繪圖（無音樂字型，會退回影像 OMR），但含原生文字層與向量 < 開口線
            pdf_path = os.path.join(td, "hybrid_flute.pdf")
            doc = fitz.open()
            pg = doc.new_page(width=595, height=420)
            pg.insert_text((240, 42), "Sonatina", fontsize=18)
            pg.insert_text((45, 76), "Flute Solo", fontsize=12)
            pg.insert_text((85, 102), "Andante", fontsize=11)
            sp_pt = 8.0
            sy0 = 128.0
            for k in range(5):
                pg.draw_line((45, sy0 + k * sp_pt), (550, sy0 + k * sp_pt), color=(0, 0, 0), width=0.9)
            for bx in (45, 220, 390, 550):
                pg.draw_line((bx, sy0), (bx, sy0 + 4 * sp_pt), color=(0, 0, 0), width=1.1)
            for nx in (110, 148, 185, 255, 300, 345, 430, 480, 520):
                ny = sy0 + 2.0 * sp_pt
                pg.draw_oval(fitz.Rect(nx - 4.2, ny - 3.0, nx + 4.2, ny + 3.0), color=(0, 0, 0), fill=(0, 0, 0))
                pg.draw_line((nx + 3.8, ny), (nx + 3.8, ny - 22.0), color=(0, 0, 0), width=1.0)
            # 原生文字層強弱 pp / f 與向量 < 開口線
            pg.insert_text((104, sy0 + 4 * sp_pt + 18), "pp", fontsize=11)
            pg.draw_line((250, sy0 + 4 * sp_pt + 15), (355, sy0 + 4 * sp_pt + 10), color=(0, 0, 0), width=0.9)
            pg.draw_line((250, sy0 + 4 * sp_pt + 15), (355, sy0 + 4 * sp_pt + 20), color=(0, 0, 0), width=0.9)
            pg.insert_text((425, sy0 + 4 * sp_pt + 18), "f", fontsize=11)
            doc.save(pdf_path)
            doc.close()

            page = AutoScrollPage()
            page.load_file(pdf_path)
            self.assertEqual(page.timbre_combo.currentText(), "長笛")
            self.assertEqual(page.bpm_spin.value(), 76)
            hyb_labels = [r[4] for r in page._analysis.pages[0].raw_expressions]
            self.assertIn("pp", hyb_labels)
            self.assertIn("<", hyb_labels)
            self.assertIn("f", hyb_labels)
            page.cleanup()

            # 3. 合成單行低音譜號 + 2♯ 調號 (D 大調: F#, C#) + 五線譜上方表情 (< / f) + 置中副標題樂器 (Violin)
            W, H = 1400, 520
            qimg = QImage(W, H, QImage.Format.Format_RGB888)
            qimg.fill(QColor(255, 255, 255))
            p = QPainter(qimg)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QColor(0, 0, 0))
            sub_f = QFont("Sans Serif", 20)
            sub_f.setBold(True)
            p.setFont(sub_f)
            p.drawText(QRectF(420, 48, 560, 42), Qt.AlignmentFlag.AlignCenter, "for Violin")

            sp = 16.0
            sy0 = 240.0
            sy_bot = sy0 + 4.0 * sp
            p.setPen(QPen(QColor(0, 0, 0), 2.0))
            for k in range(5):
                p.drawLine(QPointF(80.0, sy0 + k * sp), QPointF(1320.0, sy0 + k * sp))
            for bx in (80.0, 560.0, 960.0, 1320.0):
                p.drawLine(QPointF(bx, sy0), QPointF(bx, sy_bot))

            # 繪製低音譜號（完全位於五線內 + 第 4 線兩側雙點）
            p.setBrush(QBrush(QColor(0, 0, 0)))
            p.drawEllipse(QPointF(98.0, sy0 + sp * 1.0), 5.0, 5.0)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0), 3.4))
            p.drawArc(QRectF(88.0, sy0 + sp * 0.15, sp * 1.6, sp * 2.7), -45 * 16, 180 * 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(0, 0, 0)))
            p.drawEllipse(QPointF(122.0, sy0 + sp * 0.5), 3.2, 3.2)
            p.drawEllipse(QPointF(122.0, sy0 + sp * 1.5), 3.2, 3.2)

            # 繪製低音譜號 2♯ 調號：F3 (step 6 = sy_bot - 3*sp) 與 C3 (step 3 = sy_bot - 1.5*sp)
            def _draw_sharp(cx_s: float, cy_s: float):
                p.setPen(QPen(QColor(0, 0, 0), 2.2))
                p.drawLine(QPointF(cx_s - 3.5, cy_s - 13.0), QPointF(cx_s - 3.5, cy_s + 13.0))
                p.drawLine(QPointF(cx_s + 3.5, cy_s - 13.0), QPointF(cx_s + 3.5, cy_s + 13.0))
                p.setPen(QPen(QColor(0, 0, 0), 3.2))
                p.drawLine(QPointF(cx_s - 6.5, cy_s - 3.0), QPointF(cx_s + 6.5, cy_s - 6.0))
                p.drawLine(QPointF(cx_s - 6.5, cy_s + 6.0), QPointF(cx_s + 6.5, cy_s + 3.0))

            _draw_sharp(152.0, sy_bot - 3.0 * sp)  # F#3 (step 6)
            _draw_sharp(174.0, sy_bot - 1.5 * sp)  # C#3 (step 3)

            # 繪製音符：F3 (step 6) 與 C3 (step 3)，依 2♯ 應自動轉為 F#3 與 C#3
            p.setPen(QPen(QColor(0, 0, 0), 2.0))
            p.setBrush(QBrush(QColor(0, 0, 0)))
            for nx, ny in (
                (260.0, sy_bot - 3.0 * sp),
                (380.0, sy_bot - 1.5 * sp),
                (660.0, sy_bot - 2.0 * sp),
                (820.0, sy_bot - 3.0 * sp),
            ):
                p.drawEllipse(QPointF(nx, ny), 8.5, 6.2)
                p.drawLine(QPointF(nx - 8.0, ny), QPointF(nx - 8.0, ny + 3.0 * sp))

            # 五線譜「上方」繪製漸強開口線 <
            p.setPen(QPen(QColor(0, 0, 0), 2.2))
            p.drawLine(QPointF(620.0, sy0 - sp * 1.9), QPointF(890.0, sy0 - sp * 2.5))
            p.drawLine(QPointF(620.0, sy0 - sp * 1.9), QPointF(890.0, sy0 - sp * 1.3))
            p.end()

            ptr = qimg.constBits()
            ptr.setsize(H * qimg.bytesPerLine())
            rgb_arr = np.frombuffer(ptr, dtype=np.uint8).reshape(H, qimg.bytesPerLine())[:, :W * 3].reshape(H, W, 3).copy()
            ana_omr = ScoreAnalyzer().analyze_pages([rgb_arr], beats_per_measure=4.0)
            self.assertEqual(ana_omr.detected_instrument_timbre, "小提琴")
            self.assertEqual(ana_omr.pages[0].staves[0].clef, "bass")
            self.assertEqual(ana_omr.detected_key_fifths, 2)
            note_names = [e.note_name for e in ana_omr.events if not e.is_rest]
            self.assertIn("F#3", note_names)
            self.assertIn("C#3", note_names)
            above_labels = [r[4] for r in ana_omr.pages[0].raw_expressions]
            self.assertIn("<", above_labels)

    def test_pdf_vector_segmented_barlines_and_beam_adjacent_staff_lines(self):
        """驗證 MuseScore 4 多聲部向量 PDF 兩項通病修復：
        1. 跨行小節線拆分為逐行首尾相接垂直線段時，自動合併為貫穿全系統小節線（絕不把整行 6 小節壓成 1 小節）
        2. 譜線旁 1.2pt 存在水平連槓時，以 0.65pt 緊密聚合 + 長度加權平均 + 梳狀搜尋完整保留全部聲部五線譜
        """
        from types import SimpleNamespace
        from src.core.pdf_vector_analyzer import PDFVectorAnalyzer

        # 模擬 4 聲部系統 (st0..st3)，每條小節線被拆成 4 段首尾微重疊垂直線段，且 st1/st2 第 4 線旁 1.2pt 有水平連槓
        staff_tops = (100.0, 150.0, 200.0, 250.0)
        sp = 5.0
        drawings = []
        for sy0 in staff_tops:
            for k in range(5):
                yk = sy0 + k * sp
                drawings.append({"items": [("l", SimpleNamespace(x=70.0, y=yk), SimpleNamespace(x=550.0, y=yk))]})
        # st1 第 4 線 (165.0) 上方 1.2pt 加入短連槓 (163.8)
        drawings.append({"items": [("l", SimpleNamespace(x=120.0, y=163.8), SimpleNamespace(x=150.0, y=163.8))]})
        # 每條小節線 (x = 70, 190, 310, 430, 550) 皆拆為 4 段首尾相接線段
        for bx in (70.0, 190.0, 310.0, 430.0, 550.0):
            for y0_s, y1_s in ((99.8, 150.0), (149.8, 200.0), (199.8, 250.0), (249.8, 270.2)):
                drawings.append({"items": [("l", SimpleNamespace(x=bx, y=y0_s), SimpleNamespace(x=bx, y=y1_s))]})

        fake_page = SimpleNamespace(get_drawings=lambda: drawings)
        h_segs, v_segs = PDFVectorAnalyzer._extract_line_segments(fake_page)
        staves = PDFVectorAnalyzer._group_staff_lines(h_segs, pw=595.0, ph=842.0)
        self.assertEqual(len(staves), 4)

        sys_groups = PDFVectorAnalyzer._group_systems(staves, v_segs)
        self.assertEqual(sys_groups, [[0, 1, 2, 3]])

        for st in staves:
            st.header_end_x = 100.0
            PDFVectorAnalyzer._find_staff_barlines(
                st, v_segs, sys_top=staves[0].y_top, sys_bot=staves[-1].y_bot, is_multi_staff=True
            )
            # 內部 3 條 + 右端 1 條 = 4 條小節線 (共 4 小節，絕不可壓成 1 小節！)
            self.assertEqual(len(st.barlines_x), 4)

    def test_pdf_vector_cross_system_abbreviation_unification_and_piano_pair_label(self):
        """驗證跨系統樂器名稱統一與獨奏＋鋼琴譜置中標籤：
        1. 第一系統 Violin + 置中 Piano (RH/LH)，第二系統縮寫 Vn. + Pno. (或異語 小提琴/鋼琴) 皆統一為首系統主名稱
        2. 獨奏＋鋼琴分群斷開式小節線 (小提琴單行線 + 鋼琴雙行線) 正確辨識全部小節，且支援 MScore 降記號 0xE114
        """
        from types import SimpleNamespace
        from src.core.expression_utils import guess_instrument_from_text
        from src.core.pdf_vector_analyzer import PDFVectorAnalyzer, _FLATS, _VecStaff

        self.assertEqual(guess_instrument_from_text("Vn.")[1], "小提琴")
        self.assertEqual(guess_instrument_from_text("Pno.")[1], "鋼琴")
        self.assertIn(0xE114, _FLATS)

        # 模擬 2 系統（每系統 3 行：Violin + Piano RH + Piano LH），第二系統改用縮寫 Vn. / Pno.
        staves = [
            _VecStaff([110 + k * 5.0 for k in range(5)], 75.0, 560.0, 5.0),
            _VecStaff([160 + k * 5.0 for k in range(5)], 75.0, 560.0, 5.0),
            _VecStaff([210 + k * 5.0 for k in range(5)], 75.0, 560.0, 5.0),
            _VecStaff([310 + k * 5.0 for k in range(5)], 65.0, 560.0, 5.0),
            _VecStaff([360 + k * 5.0 for k in range(5)], 65.0, 560.0, 5.0),
            _VecStaff([410 + k * 5.0 for k in range(5)], 65.0, 560.0, 5.0),
        ]
        # 驗證置中於 st1/st2 之間的 Piano 與 st4/st5 之間的 Pno. 能自動配對為 RH/LH
        fake_text_dict = {
            "blocks": [{
                "type": 0,
                "lines": [
                    {"bbox": [25.0, 114.0, 58.0, 126.0], "spans": [{"text": "Violin"}]},
                    {"bbox": [28.0, 189.0, 58.0, 201.0], "spans": [{"text": "Piano"}]},
                    {"bbox": [28.0, 314.0, 50.0, 326.0], "spans": [{"text": "Vn."}]},
                    {"bbox": [25.0, 389.0, 50.0, 401.0], "spans": [{"text": "Pno."}]},
                ],
            }]
        }
        fake_page = SimpleNamespace(get_text=lambda mode: fake_text_dict)
        labels = PDFVectorAnalyzer._extract_left_staff_labels(fake_page, staves)
        self.assertEqual(labels[0], "Violin")
        self.assertEqual(labels[1], "Piano RH")
        self.assertEqual(labels[2], "Piano LH")
        self.assertEqual(labels[3], "Vn.")
        self.assertEqual(labels[4], "Pno. RH")
        self.assertEqual(labels[5], "Pno. LH")

        # 驗證獨奏小提琴＋鋼琴分群斷開式小節線（小提琴 110..130、鋼琴 160..230，僅最右端 560 貫穿全系統 110..230）
        v_segs = [
            (240.0, 110.0, 130.0), (240.0, 160.0, 230.0),
            (400.0, 110.0, 130.0), (400.0, 160.0, 230.0),
            (560.0, 110.0, 230.0),
        ]
        sys0 = staves[:3]
        for st in sys0:
            st.header_end_x = 100.0
            PDFVectorAnalyzer._find_staff_barlines(
                st, v_segs, sys_top=110.0, sys_bot=230.0, is_multi_staff=True, sys_staves=sys0
            )
        PDFVectorAnalyzer._align_system_barlines(sys0, [[0, 1, 2]])
        for st in sys0:
            self.assertEqual(len(st.barlines_x), 3)

    def test_universal_cross_system_part_name_unification(self):
        """驗證通用跨系統樂器名稱統一規則 (unify_score_part_names)：
        1. 第 1 系統為 Violin / Piano RH / Piano LH；第 2 系統縮寫 (Vn. / Pno.)、第 3 系統異語 (小提琴 / 鋼琴)、
           第 4 系統隱藏獨奏行僅剩 Pno. RH/LH，全部自動統一回首系統標準名稱與音色。
        2. 同音色多聲部（如 Violin 1 / Violin 2）維持各自獨立，不會被誤合併。
        """
        from src.core.expression_utils import unify_score_part_names
        from src.core.score_analyzer import MeasureInfo, NoteEvent, PageAnalysis, ScoreAnalysis, StaffInfo

        def _mk_staff(s_idx: int, sys_idx: int, grp: list, part_name: str, timbre: str) -> StaffInfo:
            ev = NoteEvent(
                event_index=s_idx + 1, page_index=0, staff_index=s_idx, measure_number=1,
                note_index_in_measure=0, notes_in_measure=1, x_norm=0.3, y_norm=0.2,
                beat_offset=0.0, duration_beats=4.0, midi_note=69, note_name="A4",
                note_type="全音符 (1/1)", part_name=part_name, instrument_timbre=timbre,
            )
            m = MeasureInfo(
                page_index=0, staff_index=s_idx, measure_number=1,
                x_start_norm=0.1, x_end_norm=0.9, y_top_norm=0.1, y_bot_norm=0.15,
                beat_start=0.0, beat_end=4.0, notes=[ev],
            )
            return StaffInfo(
                page_index=0, staff_index=s_idx, y_top_norm=0.1, y_bot_norm=0.15,
                x_left_norm=0.1, x_right_norm=0.9, spacing_norm=0.01,
                system_index=sys_idx, system_staff_indices=list(grp),
                part_name=part_name, instrument_timbre=timbre, measures=[m],
            )

        staves = [
            # System 0: canonical full English names
            _mk_staff(0, 0, [0, 1, 2], "Violin", "小提琴"),
            _mk_staff(1, 0, [0, 1, 2], "Piano RH", "鋼琴"),
            _mk_staff(2, 0, [0, 1, 2], "Piano LH", "鋼琴"),
            # System 1: abbreviations
            _mk_staff(3, 1, [3, 4, 5], "Vn.", "小提琴"),
            _mk_staff(4, 1, [3, 4, 5], "Pno. RH", "鋼琴"),
            _mk_staff(5, 1, [3, 4, 5], "Pno. LH", "鋼琴"),
            # System 2: different language (Traditional Chinese)
            _mk_staff(6, 2, [6, 7, 8], "小提琴", "小提琴"),
            _mk_staff(7, 2, [6, 7, 8], "鋼琴 RH", "鋼琴"),
            _mk_staff(8, 2, [6, 7, 8], "鋼琴 LH", "鋼琴"),
            # System 3: hidden empty Violin staff -> only Piano RH/LH with abbreviation
            _mk_staff(9, 3, [9, 10], "Pno. RH", "鋼琴"),
            _mk_staff(10, 3, [9, 10], "Pno. LH", "鋼琴"),
        ]
        page = PageAnalysis(page_index=0, width=1000, height=1400, skew_angle=0.0, staves=staves, is_grand_staff=True)
        page.events = [st.measures[0].notes[0] for st in staves]
        an = ScoreAnalysis(pages=[page], events=list(page.events), is_grand_staff=True)

        unify_score_part_names(an)
        expected = [
            ("Violin", "小提琴"), ("Piano RH", "鋼琴"), ("Piano LH", "鋼琴"),
            ("Violin", "小提琴"), ("Piano RH", "鋼琴"), ("Piano LH", "鋼琴"),
            ("Violin", "小提琴"), ("Piano RH", "鋼琴"), ("Piano LH", "鋼琴"),
            ("Piano RH", "鋼琴"), ("Piano LH", "鋼琴"),
        ]
        self.assertEqual([(st.part_name, st.instrument_timbre) for st in staves], expected)
        self.assertEqual([(ev.part_name, ev.instrument_timbre) for ev in an.events], expected)

        # 驗證同音色多聲部（Violin 1 / Violin 2）跨系統各自保留獨立名稱
        q_staves = [
            _mk_staff(0, 0, [0, 1], "Violin 1", "小提琴"),
            _mk_staff(1, 0, [0, 1], "Violin 2", "小提琴"),
            _mk_staff(2, 1, [2, 3], "Vn. 1", "小提琴"),
            _mk_staff(3, 1, [2, 3], "Vn. 2", "小提琴"),
        ]
        q_page = PageAnalysis(page_index=0, width=1000, height=1400, skew_angle=0.0, staves=q_staves, is_grand_staff=True)
        q_an = ScoreAnalysis(pages=[q_page], is_grand_staff=True)
        unify_score_part_names(q_an)
        self.assertEqual([st.part_name for st in q_staves], ["Violin 1", "Violin 2", "Violin 1", "Violin 2"])

    def test_image_omr_3_staff_violin_piano_cross_system_unification(self):
        """驗證影像 OMR (JPG/PNG 掃描樂譜) 亦完整支援 3 行獨奏＋鋼琴系統分群、左側置中標籤與跨系統縮寫統一"""
        from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPen
        from PyQt6.QtCore import Qt, QRectF

        w, h = 1500, 1450
        qimg = QImage(w, h, QImage.Format.Format_RGB888)
        qimg.fill(QColor(255, 255, 255))
        p = QPainter(qimg)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        sp = 15
        x_left, x_right = 230, 1380
        bar_xs = [x_left, 620, 1000, x_right]

        # 繪製 2 個系統，每系統 3 行五線譜（Violin + Piano RH + Piano LH）
        sys_specs = [
            ([170, 320, 470], "Violin", "Piano"),
            ([810, 960, 1110], "Vn.", "Pno."),
        ]
        for y_tops, solo_lbl, piano_lbl in sys_specs:
            # 繪製貫穿 3 行左端之系統連線與小節線
            p.setPen(QPen(QColor(0, 0, 0), 3))
            p.drawLine(x_left, y_tops[0], x_left, y_tops[-1] + 4 * sp)
            p.setPen(QPen(QColor(0, 0, 0), 2))
            for bx in bar_xs[1:]:
                p.drawLine(bx, y_tops[0], bx, y_tops[-1] + 4 * sp)

            # 繪製每行 5 條譜線與簡單四分音符
            for y0 in y_tops:
                p.setPen(QPen(QColor(0, 0, 0), 2))
                for k in range(5):
                    p.drawLine(x_left, y0 + k * sp, x_right, y0 + k * sp)
                p.setBrush(QColor(0, 0, 0))
                for m_i in range(3):
                    mx0 = bar_xs[m_i] + (75 if m_i == 0 else 45)
                    for n_i in range(2):
                        nx = mx0 + n_i * 120
                        ny = y0 + 2 * sp
                        p.drawEllipse(QRectF(nx - 9, ny - 6, 18, 12))
                        p.drawLine(nx + 8, ny, nx + 8, ny - 3 * sp)

            # 繪製左側樂器名稱（第 1 行對應 Violin / Vn.，第 2/3 行置中對應 Piano / Pno.）
            fnt = QFont("Serif", 22)
            p.setFont(fnt)
            p.setPen(QColor(0, 0, 0))
            p.drawText(QRectF(20, y_tops[0], x_left - 45, 4 * sp), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, solo_lbl)
            piano_mid_y = 0.5 * (y_tops[1] + 4 * sp + y_tops[2])
            p.drawText(QRectF(20, piano_mid_y - 25, x_left - 45, 50), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, piano_lbl)
        p.end()

        ptr = qimg.constBits()
        ptr.setsize(h * qimg.bytesPerLine())
        rgb = np.frombuffer(ptr, dtype=np.uint8).reshape(h, qimg.bytesPerLine())[:, :w * 3].reshape(h, w, 3).copy()

        an = ScoreAnalyzer().analyze_pages([rgb], beats_per_measure=4.0)
        self.assertTrue(an.is_grand_staff)
        staves = an.pages[0].staves
        self.assertEqual(len(staves), 6)
        self.assertEqual(staves[0].system_staff_indices, [0, 1, 2])
        self.assertEqual(staves[3].system_staff_indices, [3, 4, 5])
        # 第 2 系統的 Vn. / Pno. 必須與第 1 系統的 Violin / Piano RH / Piano LH 完全統一！
        self.assertEqual(
            [(s.part_name, s.instrument_timbre) for s in staves],
            [
                ("Violin", "小提琴"), ("Piano RH", "鋼琴"), ("Piano LH", "鋼琴"),
                ("Violin", "小提琴"), ("Piano RH", "鋼琴"), ("Piano LH", "鋼琴"),
            ],
        )
        self.assertEqual(staves[2].clef, "bass")
        self.assertEqual(staves[5].clef, "bass")

    def test_unlabeled_lead_follows_app_timbre_and_accompaniment_defaults_piano(self):
        """驗證通用無標示樂器規則（適用所有樂譜格式）：
        1. 前奏為 2 行鋼琴 (右手 RH / 左手 LH)，後續為 3 行主奏 (無樂器標示如 R. 或空白) + 雙行伴奏（即使曲中左手暫換高音譜號）
           -> 全曲統一為 3 個聲部，絕不分裂成 6 個假聲部！
        2. 主奏未標示樂器時，發聲音色跟隨 App 樂器選單；伴奏聲部一律預設為「鋼琴」。
        """
        from src.core.expression_utils import unify_score_part_names
        from src.core.score_analyzer import MeasureInfo, NoteEvent, PageAnalysis, ScoreAnalysis, StaffInfo

        def _mk(s_idx: int, sys_idx: int, grp: list, clef: str, part_name: str, timbre: str) -> StaffInfo:
            ev = NoteEvent(
                event_index=s_idx + 1, page_index=0, staff_index=s_idx, measure_number=1,
                note_index_in_measure=0, notes_in_measure=1, x_norm=0.3, y_norm=0.2,
                beat_offset=0.0, duration_beats=4.0, midi_note=69, note_name="A4",
                note_type="全音符 (1/1)", part_name=part_name, instrument_timbre=timbre,
            )
            m = MeasureInfo(
                page_index=0, staff_index=s_idx, measure_number=1,
                x_start_norm=0.1, x_end_norm=0.9, y_top_norm=0.1, y_bot_norm=0.15,
                beat_start=0.0, beat_end=4.0, notes=[ev],
            )
            return StaffInfo(
                page_index=0, staff_index=s_idx, y_top_norm=0.1, y_bot_norm=0.15,
                x_left_norm=0.1, x_right_norm=0.9, spacing_norm=0.01, clef=clef,
                system_index=sys_idx, system_staff_indices=list(grp),
                part_name=part_name, instrument_timbre=timbre, measures=[m],
            )

        staves = [
            # System 0: 2-staff piano intro
            _mk(0, 0, [0, 1], "treble", "右手 RH", "鋼琴"),
            _mk(1, 0, [0, 1], "bass", "左手 LH", "鋼琴"),
            # System 1: 3-staff vocal/solo ('R.') + unlabeled piano accompaniment
            _mk(2, 1, [2, 3, 4], "treble", "R.", ""),
            _mk(3, 1, [2, 3, 4], "treble", "", ""),
            _mk(4, 1, [2, 3, 4], "bass", "", ""),
            # System 2: 3-staff where LH temporarily switches to treble clef
            _mk(5, 2, [5, 6, 7], "treble", "R.", ""),
            _mk(6, 2, [5, 6, 7], "treble", "", ""),
            _mk(7, 2, [5, 6, 7], "treble", "", ""),
        ]
        page = PageAnalysis(page_index=0, width=1000, height=1400, skew_angle=0.0, staves=staves, is_grand_staff=True)
        page.events = [st.measures[0].notes[0] for st in staves]
        an = ScoreAnalysis(pages=[page], events=list(page.events), is_grand_staff=True)

        unify_score_part_names(an)
        self.assertEqual(
            [(s.part_name, s.instrument_timbre) for s in staves],
            [
                ("右手 RH", "鋼琴"), ("左手 LH", "鋼琴"),
                ("R.", ""), ("右手 RH", "鋼琴"), ("左手 LH", "鋼琴"),
                ("R.", ""), ("右手 RH", "鋼琴"), ("左手 LH", "鋼琴"),
            ],
        )

        # 驗證 AutoScrollPage 發聲音色規則：主奏 (R.) 回傳 None -> 跟隨 App 樂器設定；伴奏 (右手 RH / 左手 LH) 回傳 '鋼琴'
        ui = AutoScrollPage()
        ui._analysis = an
        ui._rebuild_part_mixer_ui()
        self.assertEqual(len(ui._part_checkboxes), 3)
        self.assertIsNone(ui._resolve_event_timbre(staves[2].measures[0].notes[0], 3))
        self.assertEqual(ui._resolve_event_timbre(staves[3].measures[0].notes[0], 3), "鋼琴")
        self.assertEqual(ui._resolve_event_timbre(staves[4].measures[0].notes[0], 3), "鋼琴")

    def test_mid_piece_time_signature_change_and_tempo_expressions(self):
        """驗證全格式曲中換拍號 (4/4 -> 2/4) 與全表情速度變化 (accel. / p rit. / a tempo / Frischka)"""
        from src.core.expression_utils import (
            ExpressionDirective,
            apply_expression_directives,
            parse_all_expressions_from_text,
            parse_tempo_marking,
        )

        # 1. 複合文字與 SMuFL 混合解析：'p rit.' 與 '\ue520\ue520 rit.' 必須同時解出強弱與漸慢
        p_rit = parse_all_expressions_from_text("p rit.")
        self.assertIn(("level", "p"), [(k, l) for k, l, _ in p_rit])
        self.assertIn(("rit", "rit."), [(k, l) for k, l, _ in p_rit])

        sm_pp_rit = parse_all_expressions_from_text("\ue520\ue520 rit.")
        self.assertIn(("level", "pp"), [(k, l) for k, l, _ in sm_pp_rit])
        self.assertIn(("rit", "rit."), [(k, l) for k, l, _ in sm_pp_rit])

        self.assertEqual(parse_all_expressions_from_text("accel.")[0][0], "accel")
        self.assertEqual(parse_all_expressions_from_text("a tempo")[0][0], "a_tempo")
        self.assertEqual(parse_tempo_marking("Frischka"), 156)

        # 2. MusicXML 曲中換拍號 (M1=4/4, M2=2/4) + accel. / p rit. / a tempo 載入與 UI 拍號動態切換驗證
        xml_path = os.path.join(self.tmpdir.name, "mid_ts_tempo.musicxml")
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Violin</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
      <direction><direction-type><words>accel.</words></direction-type></direction>
      <note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <direction><direction-type><words>p rit.</words></direction-type></direction>
      <note><pitch><step>E</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>F</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
    </measure>
    <measure number="2">
      <attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>
      <direction><direction-type><words>a tempo</words></direction-type></direction>
      <note><pitch><step>G</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>A</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
    </measure>
  </part>
</score-partwise>
"""
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(xml_path))
        st0 = ui._analysis.pages[0].staves[0]
        self.assertEqual(st0.measures[0].time_sig, "4/4")
        self.assertEqual(st0.measures[1].time_sig, "2/4")
        self.assertAlmostEqual(st0.measures[0].beat_end - st0.measures[0].beat_start, 4.0, places=2)
        self.assertAlmostEqual(st0.measures[1].beat_end - st0.measures[1].beat_start, 2.0, places=2)

        # 驗證速度曲線：accel. 期間加速 (>1.0)、p rit. 期間減速 (<1.0) 且音量變小 (p)、a tempo 回到原速 (=1.0)
        evs = [e for e in ui._analysis.events if not e.is_rest]
        self.assertGreater(evs[1].tempo_scale, 1.05)   # D5 during accel.
        self.assertLess(evs[3].tempo_scale, 0.90)      # F5 during rit.
        self.assertLess(evs[3].velocity_scale, 0.70)   # p dynamic from 'p rit.'
        self.assertAlmostEqual(evs[4].tempo_scale, 1.0, places=2)  # G5 at a tempo

        # 驗證播放進到第 2 小節時，工具列拍號自動更新為 2/4
        ui._current_beat = st0.measures[1].beat_start + 0.05
        ui._sync_playhead_visual(scroll_to_staff=False)
        self.assertEqual(ui.time_sig_combo.currentText(), "2/4")

    def test_smufl_dynamics_all_clefs_pitch_and_hidden_measure_box(self):
        """驗證：
        1. 官方 SMuFL 1.4 強弱編碼 (0xE52B=pp, 0xE52C=mp, 0xE52D=mf, 0xE52F=ff, 0xE530=fff) 絕不偏移誤判
        2. ScoreAnalyzer._y_to_pitch 完整支援高音 (treble) / 中音 (alto) / 次中音 (tenor) / 低音 (bass) 四種譜號
        3. AutoScrollPage 隱藏左側重複紅框 measure_label 以保持畫面簡潔
        """
        from src.core.expression_utils import decode_smufl_dynamic_span

        self.assertEqual(decode_smufl_dynamic_span("\ue52b"), "pp")
        self.assertEqual(decode_smufl_dynamic_span("\ue52c"), "mp")
        self.assertEqual(decode_smufl_dynamic_span("\ue52d"), "mf")
        self.assertEqual(decode_smufl_dynamic_span("\ue52f"), "ff")
        self.assertEqual(decode_smufl_dynamic_span("\ue530"), "fff")

        # 驗證第 1 線 (y == y_bot) 與第 3 線 (y == y_bot - 2*sp) 在四種譜號之正確音高
        self.assertEqual(ScoreAnalyzer._y_to_pitch(100.0, 100.0, 10.0, clef="treble"), (64, "E4"))
        self.assertEqual(ScoreAnalyzer._y_to_pitch(100.0, 100.0, 10.0, clef="alto"), (53, "F3"))
        self.assertEqual(ScoreAnalyzer._y_to_pitch(80.0, 100.0, 10.0, clef="alto"), (60, "C4"))
        self.assertEqual(ScoreAnalyzer._y_to_pitch(100.0, 100.0, 10.0, clef="tenor"), (50, "D3"))
        self.assertEqual(ScoreAnalyzer._y_to_pitch(70.0, 100.0, 10.0, clef="tenor"), (60, "C4"))
        self.assertEqual(ScoreAnalyzer._y_to_pitch(100.0, 100.0, 10.0, clef="bass"), (43, "G2"))

        ui = AutoScrollPage()
        self.assertTrue(ui.measure_label.isHidden())

    def test_trill_synthesis_and_metronome_2_measure_count_in(self):
        """驗證：
        1. 全格式顫音 (tr~~~~~) 依調號正確計算上方自然鄰音、合成顫音波形並於播放時呼叫 play_trill
        2. 自動翻譜工具列之節拍器 CheckBox 位於 BPM 與拍號之間，且不論是否勾選，播放前皆先響 2 小節預備拍再開始播放；
           勾選時播放期間持續跟拍響節拍器，未勾選時正式播放不響節拍器。
        """
        import time as _t
        from src.core.expression_utils import trill_upper_midi
        from src.core.note_synth import NoteSynthesizer

        # 1. 驗證調號自然音階上方鄰音：C大調 E5->F5 (+1), F5->G5 (+2)；D大調 (2♯: F#, C#) E5->F#5 (+2), F#5->G5 (+1)
        self.assertEqual(trill_upper_midi(76, key_fifths=0), 77)
        self.assertEqual(trill_upper_midi(77, key_fifths=0), 79)
        self.assertEqual(trill_upper_midi(76, key_fifths=2), 78)
        self.assertEqual(trill_upper_midi(78, key_fifths=2), 79)

        # 驗證顫音波形合成非靜音且為立體聲 16-bit PCM
        synth = NoteSynthesizer()
        tr_wave = synth.synthesize_trill_wave(76, 78, duration_sec=0.5, timbre="小提琴")
        self.assertEqual(tr_wave.ndim, 2)
        self.assertGreater(int(np.max(np.abs(tr_wave))), 500)

        # 2. MusicXML 含顫音 (<trill-mark/>) + 2/4 拍（2 小節預備拍 = 4 拍）
        xml_path = os.path.join(self.tmpdir.name, "trill_metro.musicxml")
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Violin</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>4</divisions>
        <key><fifths>2</fifths></key>
        <time><beats>2</beats><beat-type>4</beat-type></time>
        <clef><sign>G</sign><line>2</line></clef>
      </attributes>
      <note>
        <pitch><step>E</step><octave>5</octave></pitch>
        <duration>8</duration><type>half</type>
        <notations><ornaments><trill-mark/></ornaments></notations>
      </note>
    </measure>
    <measure number="2">
      <note><pitch><step>F</step><alter>1</alter><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
      <note><pitch><step>G</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
    </measure>
  </part>
</score-partwise>
"""
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        ui = AutoScrollPage()
        self.assertTrue(ui.load_file(xml_path))
        self.assertFalse(ui.metronome_chk.isChecked())

        clicks = []
        trills_played = []
        ui._synth.play_metronome_click = lambda accent=False: clicks.append(bool(accent))
        ui._synth.play_trill = lambda m, up, duration_sec=0.5, volume_scale=1.0, timbre=None: trills_played.append((m, up))
        ui._synth.play_note = lambda *a, **kw: None
        ui._synth.play_chord = lambda *a, **kw: None

        # 未勾選節拍器時起播：仍必須先響 2 小節預備拍 (2/4 拍 -> 4 下：強、弱、強、弱)，再正式觸發顫音 (E5=76, F#5=78)
        ui._bpm = 120
        ui._scroll_speed = 1.0
        ui._start_playing(count_in=True)
        self.assertTrue(ui._count_in_active)
        self.assertEqual(clicks, [True])
        self.assertEqual(trills_played, [])

        # 每 tick 0.25s @ 120 BPM = 0.5 拍，跑 8 個 tick = 4.0 拍完成 2 小節預備拍並開始播放第 1 音顫音
        for _ in range(8):
            ui._last_tick_time = _t.perf_counter() - 0.25
            ui._on_scroll_tick()
        self.assertFalse(ui._count_in_active)
        self.assertEqual(clicks, [True, False, True, False])
        self.assertEqual(trills_played, [(76, 78)])

        # 勾選節拍器後繼續推進：正式播放期間持續跟拍響節拍器
        ui.metronome_chk.setChecked(True)
        clicks_before = len(clicks)
        for _ in range(4):
            ui._last_tick_time = _t.perf_counter() - 0.25
            ui._on_scroll_tick()
        self.assertGreater(len(clicks), clicks_before)
        ui._stop_playing()


if __name__ == "__main__":
    unittest.main()
