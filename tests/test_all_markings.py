"""全面驗證所有樂譜標示（表情、速度、裝飾音、特殊奏法、八度線、震音、滑音、轉調／換譜號、一二房反覆與 D.C./D.S./Coda 導航）之解析、繪製、時間軸展開與音訊合成測試"""

import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PyQt6.QtWidgets import QApplication

os.environ["QT_QPA_PLATFORM"] = "offscreen"
_app = QApplication.instance() or QApplication([])

from src.core.expression_utils import (
    ExpressionDirective,
    apply_expression_directives,
    parse_all_expressions_from_text,
    parse_tempo_marking,
    trill_lower_midi,
    trill_upper_midi,
)
from src.core.note_synth import NoteSynthesizer
from src.core.score_analyzer import MeasureInfo, NoteEvent, PageAnalysis, ScoreAnalysis, ScoreAnalyzer, StaffInfo
from src.core.symbolic_score_loader import SymbolicScoreLoader
from src.ui.auto_scroll_page import AutoScrollPage


class TestAllScoreMarkings(unittest.TestCase):
    def setUp(self):
        self.temp_files = []

    def tearDown(self):
        for p in self.temp_files:
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

    def test_multilingual_expression_and_tempo_parsing(self):
        # 法文與德文速度標示
        self.assertIsNotNone(parse_tempo_marking("Un peu plus lent"))
        self.assertLess(parse_tempo_marking("Un peu plus lent"), 80)
        self.assertIsNotNone(parse_tempo_marking("Langsam"))
        self.assertGreater(parse_tempo_marking("Allegro molto vivace"), 160)

        # 弱音器、撥弦、漸快漸慢與極弱標示
        kinds_sord = [k for k, _, _ in parse_all_expressions_from_text("avec Sourdine")]
        self.assertIn("mute", kinds_sord)
        kinds_unmute = [k for k, _, _ in parse_all_expressions_from_text("senza sord.")]
        self.assertIn("unmute", kinds_unmute)
        kinds_ppp = [(k, lbl) for k, lbl, _ in parse_all_expressions_from_text("poco più pp")]
        self.assertIn(("level", "ppp"), kinds_ppp)
        kinds_pressez = [k for k, _, _ in parse_all_expressions_from_text("pressez")]
        self.assertIn("accel", kinds_pressez)
        kinds_riten = [k for k, _, _ in parse_all_expressions_from_text("ritenuto")]
        self.assertIn("rit", kinds_riten)

        # 依調號推算上下鄰音（C 小調 -3 降號：G4=67 上鄰音為 Ab4=68、下鄰音為 F4=65）
        self.assertEqual(trill_upper_midi(67, key_fifths=-3), 68)
        self.assertEqual(trill_lower_midi(67, key_fifths=-3), 65)

    def test_synthesizer_ornaments_arpeggio_glissando_tremolo_and_mute(self):
        synth = NoteSynthesizer()

        # 波音、下波音、迴音、逆迴音
        for orn_kind in ("mordent", "lower_mordent", "turn", "inverted_turn"):
            pcm = synth.synthesize_ornament_wave(69, 71, 67, kind=orn_kind, duration_sec=0.35, timbre="小提琴")
            self.assertGreater(len(pcm), 4000)
            self.assertGreater(int(np.max(np.abs(pcm))), 500)

        # 上行與下行琶音
        pcm_arp_up = synth.synthesize_arpeggio_wave([60, 64, 67, 72], duration_sec=0.45, timbre="鋼琴", downward=False)
        pcm_arp_dn = synth.synthesize_arpeggio_wave([60, 64, 67, 72], duration_sec=0.45, timbre="鋼琴", downward=True)
        self.assertGreater(len(pcm_arp_up), 6000)
        self.assertFalse(np.array_equal(pcm_arp_up, pcm_arp_dn))

        # 滑音 (Glissando)
        pcm_gliss = synth.synthesize_glissando_wave(60, 72, duration_sec=0.4, timbre="小提琴")
        self.assertGreater(len(pcm_gliss), 5000)
        self.assertGreater(int(np.max(np.abs(pcm_gliss))), 500)

        # 單音弓震音 vs 雙和弦交替震音
        pcm_trem_single = synth.synthesize_tremolo_wave([67], [67], duration_sec=0.4, timbre="小提琴")
        pcm_trem_pair = synth.synthesize_tremolo_wave([48], [60], duration_sec=0.4, timbre="鋼琴")
        self.assertGreater(len(pcm_trem_single), 5000)
        self.assertGreater(len(pcm_trem_pair), 5000)

        # 弱音器 (con sord.) 與泛音 (Harmonic) 音色濾波
        pcm_norm = synth.synthesize_wave(69, duration_sec=0.25, timbre="小提琴")
        pcm_mute = synth.synthesize_wave(69, duration_sec=0.25, timbre="小提琴", muted=True)
        pcm_harm = synth.synthesize_wave(69, duration_sec=0.25, timbre="小提琴", harmonic=True)
        self.assertFalse(np.array_equal(pcm_norm, pcm_mute))
        self.assertFalse(np.array_equal(pcm_norm, pcm_harm))

    def test_musescore_comprehensive_markings_parsing_and_engraving(self):
        """測試單一 .mscx 涵蓋：左手撥弦 +/-、pizz./arco、avec Sourdine、8va、波音/迴音、上下弓、泛音、琶音、滑音、雙音震音與轉調換譜號。"""
        mscx_content = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="3.02">
  <Score>
    <Division>480</Division>
    <Part>
      <Staff id="1"><StaffType group="pitched"/></Staff>
      <trackName>Violin</trackName>
      <Instrument><trackName>Violin</trackName><Channel><program value="40"/></Channel></Instrument>
    </Part>
    <Part>
      <Staff id="2"><StaffType group="pitched"/></Staff>
      <trackName>Piano</trackName>
      <Instrument><trackName>Piano</trackName><Channel><program value="0"/></Channel></Instrument>
    </Part>
    <Staff id="1">
      <Measure>
        <voice>
          <KeySig><accidental>-3</accidental></KeySig>
          <TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig>
          <StaffText><text>avec Sourdine</text></StaffText>
          <PlayTechAnnotation><playTechType>pizzicato</playTechType><text>+</text></PlayTechAnnotation>
          <Chord>
            <durationType>quarter</durationType>
            <Articulation><subtype>articDownBowAbove</subtype></Articulation>
            <Note><pitch>67</pitch></Note>
          </Chord>
          <PlayTechAnnotation><text>-</text></PlayTechAnnotation>
          <Chord>
            <durationType>quarter</durationType>
            <Articulation><subtype>articUpBowAbove</subtype></Articulation>
            <Ornament><subtype>ornamentShortTrill</subtype></Ornament>
            <Note><pitch>68</pitch></Note>
          </Chord>
          <Chord>
            <durationType>quarter</durationType>
            <Ornament><subtype>ornamentTurn</subtype></Ornament>
            <Articulation><subtype>harmonic</subtype></Articulation>
            <Note><pitch>70</pitch></Note>
          </Chord>
          <Chord>
            <durationType>quarter</durationType>
            <Breath><symbol>breathMarkComma</symbol></Breath>
            <Note>
              <pitch>72</pitch>
              <Spanner type="Glissando"><Glissando><play>1</play></Glissando><next><location><measures>1</measures><fractions>-3/4</fractions></location></next></Spanner>
            </Note>
          </Chord>
        </voice>
      </Measure>
      <Measure>
        <voice>
          <KeySig><accidental>0</accidental></KeySig>
          <Spanner type="Ottava">
            <Ottava><subtype>8va</subtype></Ottava>
            <next><location><fractions>1/2</fractions></location></next>
          </Spanner>
          <Chord>
            <durationType>half</durationType>
            <Note><pitch>76</pitch></Note>
          </Chord>
          <Spanner type="Ottava">
            <prev><location><fractions>-1/2</fractions></location></prev>
          </Spanner>
          <StaffText><text>senza sord.</text></StaffText>
          <StaffText><text>pizz.</text></StaffText>
          <Chord>
            <durationType>quarter</durationType>
            <Note><pitch>76</pitch></Note>
          </Chord>
          <StaffText><text>arco</text></StaffText>
          <Chord>
            <durationType>quarter</durationType>
            <Note><pitch>77</pitch></Note>
          </Chord>
        </voice>
      </Measure>
    </Staff>
    <Staff id="2">
      <Measure>
        <voice>
          <Clef><concertClefType>F</concertClefType></Clef>
          <KeySig><accidental>-3</accidental></KeySig>
          <TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig>
          <Chord>
            <duration>1/4</duration>
            <durationType>half</durationType>
            <Tremolo><subtype>c16</subtype></Tremolo>
            <Note><pitch>48</pitch></Note>
          </Chord>
          <Chord>
            <duration>1/4</duration>
            <durationType>half</durationType>
            <Note><pitch>60</pitch></Note>
          </Chord>
          <Clef><concertClefType>G</concertClefType></Clef>
          <Chord>
            <durationType>half</durationType>
            <Arpeggio><subtype>0</subtype></Arpeggio>
            <Note><pitch>60</pitch></Note>
            <Note><pitch>64</pitch></Note>
            <Note><pitch>67</pitch></Note>
          </Chord>
        </voice>
      </Measure>
      <Measure>
        <voice>
          <KeySig><accidental>0</accidental></KeySig>
          <Chord>
            <durationType>whole</durationType>
            <Tremolo><subtype>r32</subtype></Tremolo>
            <Note><pitch>60</pitch></Note>
          </Chord>
        </voice>
      </Measure>
    </Staff>
  </Score>
</museScore>
"""
        fd, path = tempfile.mkstemp(suffix=".mscx")
        os.close(fd)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(mscx_content)
        self.temp_files.append(path)

        rgb_pages, analysis = SymbolicScoreLoader.load(path)
        self.assertEqual(len(rgb_pages), 1)
        self.assertAlmostEqual(analysis.total_beats, 8.0, places=2)

        vln_evs = [e for e in analysis.events if e.part_name == "Violin" and not e.is_rest]
        pno_evs = [e for e in analysis.events if e.part_name != "Violin" and not e.is_rest]
        self.assertEqual(len(vln_evs), 7)
        # 雙音震音的第 2 顆空心二分音符為純視覺符頭，不重複產生發聲事件，因此第 1 小節鋼琴只有 2 個發聲事件（2 拍雙音震音 + 2 拍琶音和弦）
        self.assertEqual(len(pno_evs), 3)

        # 1. 左手撥弦 '+' 只撥第 1 音，第 2 音遇到 '-' 立即恢復拉奏（且仍保留 avec Sourdine 弱音器）
        self.assertIn("左手撥弦", vln_evs[0].articulation)
        self.assertIn("撥弦", vln_evs[0].articulation)
        self.assertIn("下弓", vln_evs[0].articulation)
        self.assertIn("弱音器", vln_evs[0].articulation)

        self.assertNotIn("撥弦", vln_evs[1].articulation)
        self.assertIn("上弓", vln_evs[1].articulation)
        self.assertIn("波音", vln_evs[1].articulation)
        self.assertIn("弱音器", vln_evs[1].articulation)

        # 2. 迴音 + 泛音 + 滑音目標音高
        self.assertIn("迴音", vln_evs[2].articulation)
        self.assertIn("泛音", vln_evs[2].articulation)
        self.assertIn("滑音", vln_evs[3].articulation)
        # 第 2 小節首音在 8va 下：譜面 76 -> 實音 88
        self.assertEqual(vln_evs[4].midi_note, 88)
        self.assertEqual(vln_evs[3].gliss_target_midi, 88)

        # 3. 第 2 小節 senza sord. 解除弱音器，pizz. 僅套用第 6 音、第 7 音 arco 解除撥弦
        self.assertNotIn("弱音器", vln_evs[5].articulation)
        self.assertIn("撥弦", vln_evs[5].articulation)
        self.assertNotIn("撥弦", vln_evs[6].articulation)

        # 4. 鋼琴雙音震音、曲中換高音譜號、琶音與單音震音
        self.assertEqual(pno_evs[0].midi_notes, [48])
        self.assertEqual(pno_evs[0].tremolo_alt_notes, [60])
        self.assertAlmostEqual(pno_evs[0].duration_beats, 2.0, places=2)
        self.assertEqual(pno_evs[1].clef, "treble")
        self.assertIn("琶音", pno_evs[1].articulation)
        self.assertEqual(pno_evs[2].tremolo_alt_notes, [60])

    def test_dc_al_fine_and_ds_al_coda_timeline_expansion(self):
        """驗證 D.C. al Fine 與 D.S. al Coda (Segno -> To Coda -> Coda) 結構導航時間軸展開。"""
        # Case 1: M1 -> M2 (Fine) -> M3 -> M4 (D.C. al Fine) => 播放順序應為 [1, 2, 3, 4, 1, 2]
        ana_dc = ScoreAnalysis(beats_per_measure=4.0, enable_repeats=True)
        pa1 = PageAnalysis(page_index=0, width=800, height=1000, skew_angle=0.0)
        st1 = StaffInfo(page_index=0, staff_index=0, y_top_norm=0.1, y_bot_norm=0.2, x_left_norm=0.1, x_right_norm=0.9, spacing_norm=0.025)
        for m_i in range(1, 5):
            mi = MeasureInfo(
                page_index=0, staff_index=0, measure_number=m_i,
                x_start_norm=0.1 * m_i, x_end_norm=0.1 * (m_i + 1),
                y_top_norm=0.1, y_bot_norm=0.2,
                beat_start=(m_i - 1) * 4.0, beat_end=m_i * 4.0,
                nav_marker=("fine" if m_i == 2 else ""),
                nav_jump=("dc_al_fine" if m_i == 4 else ""),
            )
            mi.notes.append(NoteEvent(
                event_index=m_i, page_index=0, staff_index=0, measure_number=m_i,
                note_index_in_measure=1, notes_in_measure=1, x_norm=0.15 * m_i, y_norm=0.15,
                beat_offset=(m_i - 1) * 4.0, duration_beats=4.0, midi_note=60 + m_i, midi_notes=[60 + m_i],
            ))
            st1.measures.append(mi)
        pa1.staves.append(st1)
        ana_dc.pages.append(pa1)
        ScoreAnalyzer.rebuild_timeline(ana_dc, beats_per_measure=4.0, enable_repeats=True)
        played_dc = [pm.measure.measure_number for pm in ana_dc.playback_measures]
        self.assertEqual(played_dc, [1, 2, 3, 4, 1, 2])

        # Case 2: M1 -> M2(Segno) -> M3(To Coda) -> M4(D.S. al Coda) -> M5(Coda) -> M6
        # 播放順序應為 [1, 2, 3, 4, 2, 3, 5, 6]
        ana_ds = ScoreAnalysis(beats_per_measure=4.0, enable_repeats=True)
        pa2 = PageAnalysis(page_index=0, width=800, height=1000, skew_angle=0.0)
        st2 = StaffInfo(page_index=0, staff_index=0, y_top_norm=0.1, y_bot_norm=0.2, x_left_norm=0.1, x_right_norm=0.9, spacing_norm=0.025)
        markers_map = {2: "segno", 3: "tocoda", 5: "coda"}
        for m_i in range(1, 7):
            mi = MeasureInfo(
                page_index=0, staff_index=0, measure_number=m_i,
                x_start_norm=0.1 * m_i, x_end_norm=0.1 * (m_i + 1),
                y_top_norm=0.1, y_bot_norm=0.2,
                beat_start=(m_i - 1) * 4.0, beat_end=m_i * 4.0,
                nav_marker=markers_map.get(m_i, ""),
                nav_jump=("ds_al_coda" if m_i == 4 else ""),
            )
            mi.notes.append(NoteEvent(
                event_index=m_i, page_index=0, staff_index=0, measure_number=m_i,
                note_index_in_measure=1, notes_in_measure=1, x_norm=0.1 * m_i, y_norm=0.15,
                beat_offset=(m_i - 1) * 4.0, duration_beats=4.0, midi_note=60 + m_i, midi_notes=[60 + m_i],
            ))
            st2.measures.append(mi)
        pa2.staves.append(st2)
        ana_ds.pages.append(pa2)
        ScoreAnalyzer.rebuild_timeline(ana_ds, beats_per_measure=4.0, enable_repeats=True)
        played_ds = [pm.measure.measure_number for pm in ana_ds.playback_measures]
        self.assertEqual(played_ds, [1, 2, 3, 4, 2, 3, 5, 6])

    def test_auto_scroll_page_audio_dispatch_for_all_special_articulations(self):
        page = AutoScrollPage()
        ev_base = dict(
            event_index=1, page_index=0, staff_index=0, measure_number=1,
            note_index_in_measure=1, notes_in_measure=1, x_norm=0.2, y_norm=0.2,
            beat_offset=0.0, duration_beats=1.0, is_rest=False,
        )

        with patch.object(page._synth, "play_ornament") as m_orn, \
             patch.object(page._synth, "play_arpeggio") as m_arp, \
             patch.object(page._synth, "play_glissando") as m_gls, \
             patch.object(page._synth, "play_tremolo") as m_trm, \
             patch.object(page._synth, "play_note") as m_note:

            page._trigger_note_event_audio(
                NoteEvent(**ev_base, midi_note=69, midi_notes=[69], articulation="波音 (Prall),弱音器 (Mute)"),
                0.35, 1,
            )
            m_orn.assert_called_once()
            self.assertEqual(m_orn.call_args.kwargs["kind"], "mordent")
            self.assertTrue(m_orn.call_args.kwargs["muted"])

            page._trigger_note_event_audio(
                NoteEvent(**ev_base, midi_note=67, midi_notes=[60, 64, 67], articulation="琶音 (Arpeggio)"),
                0.4, 1,
            )
            m_arp.assert_called_once()

            page._trigger_note_event_audio(
                NoteEvent(**ev_base, midi_note=60, midi_notes=[60], articulation="滑音 (gliss.)", gliss_target_midi=72),
                0.5, 1,
            )
            m_gls.assert_called_once()

            page._trigger_note_event_audio(
                NoteEvent(**ev_base, midi_note=60, midi_notes=[60], tremolo_alt_notes=[60], articulation="震音 (Tremolo)"),
                0.4, 1,
            )
            m_trm.assert_called_once()

            page._trigger_note_event_audio(
                NoteEvent(**ev_base, midi_note=76, midi_notes=[76], articulation="泛音 (Harmonic)"),
                0.3, 1,
            )
            m_note.assert_called_once()
            self.assertTrue(m_note.call_args.kwargs["harmonic"])


if __name__ == "__main__":
    unittest.main()
