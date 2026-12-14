"""符號樂譜載入與高解析大譜表渲染引擎 (SymbolicScoreLoader)

原生支援 MuseScore 網站匯出的全部符號格式，免外部軟體依賴即可 100% 精準解析雙手大譜表、調號、拍號、低音譜號與和弦：
- MusicXML (.musicxml, .xml, .mxl)
- MuseScore (.mscz, .mscx)
- MIDI (.mid, .midi)

並透過 PyQt6 QPainter 抗鋸齒向量繪製高解析 A4 鋼琴雙手大譜表 / 單行樂譜頁面，
直接產生含精準歸一化座標與雙手同步時間軸之 ScoreAnalysis，無縫銜接自動捲動、紅線游標與 SoundFont 真實樂器發聲。
"""

from dataclasses import dataclass, field
import math
import os
import re
from typing import Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QBrush, QPolygonF

from src.core.expression_utils import (
    ExpressionDirective,
    apply_expression_directives,
    guess_instrument_from_text,
    parse_all_expressions_from_text,
    parse_expression_text,
    parse_tempo_marking,
)
from src.core.score_analyzer import (
    MeasureInfo,
    NoteEvent,
    PageAnalysis,
    PlaybackMeasure,
    ScoreAnalysis,
    StaffInfo,
)

SUPPORTED_SYMBOLIC_EXTS = (".musicxml", ".xml", ".mxl", ".mscz", ".mscx", ".mid", ".midi")

# 調號升降順序（以音名 C=0, D=1, E=2, F=3, G=4, A=5, B=6 表示）
_SHARP_ORDER = (3, 0, 4, 1, 5, 2, 6)  # F, C, G, D, A, E, B
_FLAT_ORDER = (6, 2, 5, 1, 4, 0, 3)   # B, E, A, D, G, C, F
_PC_TO_LETTER_SHARP = (
    (0, 0), (0, 1), (1, 0), (1, 1), (2, 0),
    (3, 0), (3, 1), (4, 0), (4, 1), (5, 0), (5, 1), (6, 0),
)
_PC_TO_LETTER_FLAT = (
    (0, 0), (1, -1), (1, 0), (2, -1), (2, 0),
    (3, 0), (4, -1), (4, 0), (5, -1), (5, 0), (6, -1), (6, 0),
)
_LETTER_NAMES = ("C", "D", "E", "F", "G", "A", "B")
_LETTER_SEMITONES = (0, 2, 4, 5, 7, 9, 11)


def key_signature_map(fifths: int) -> Dict[int, int]:
    """回傳指定調號 (-7..+7) 對應各音名 (0=C..6=B) 的預設升降值 (+1 / -1 / 0)"""
    m = {i: 0 for i in range(7)}
    f = max(-7, min(7, int(fifths)))
    if f > 0:
        for i in range(f):
            m[_SHARP_ORDER[i]] = 1
    elif f < 0:
        for i in range(-f):
            m[_FLAT_ORDER[i]] = -1
    return m


def format_key_signature_label(fifths: int) -> str:
    """將調號轉換為友善顯示標籤（如 '4♯ (E大調/C♯小調)'）"""
    f = max(-7, min(7, int(fifths)))
    names = {
        0: "C大調 / A小調",
        1: "1♯ (G大調 / E小調)",
        2: "2♯ (D大調 / B小調)",
        3: "3♯ (A大調 / F♯小調)",
        4: "4♯ (E大調 / C♯小調)",
        5: "5♯ (B大調 / G♯小調)",
        6: "6♯ (F♯大調 / D♯小調)",
        7: "7♯ (C♯大調 / A♯小調)",
        -1: "1♭ (F大調 / D小調)",
        -2: "2♭ (B♭大調 / G小調)",
        -3: "3♭ (E♭大調 / C小調)",
        -4: "4♭ (A♭大調 / F小調)",
        -5: "5♭ (D♭大調 / B♭小調)",
        -6: "6♭ (G♭大調 / E♭小調)",
        -7: "7♭ (C♭大調 / A♭小調)",
    }
    return names.get(f, "C大調")


def midi_to_note_name(midi_val: int, key_fifths: int = 0) -> str:
    """依調號偏好將 MIDI 音高轉為精準音名（如 C#4 / Bb3）"""
    octave = (int(midi_val) // 12) - 1
    pc = int(midi_val) % 12
    table = _PC_TO_LETTER_FLAT if key_fifths < 0 else _PC_TO_LETTER_SHARP
    letter_idx, acc = table[pc]
    acc_str = "#" if acc > 0 else ("b" if acc < 0 else "")
    return f"{_LETTER_NAMES[letter_idx]}{acc_str}{octave}"


def midi_to_staff_step(midi_val: int, clef: str, key_fifths: int = 0) -> Tuple[int, int]:
    """計算 MIDI 音高在指定譜號上的半間階數 (0 = 底線: 高音 E4 / 低音 G2) 與需顯示的臨時記號"""
    octave = (int(midi_val) // 12) - 1
    pc = int(midi_val) % 12
    table = _PC_TO_LETTER_FLAT if key_fifths < 0 else _PC_TO_LETTER_SHARP
    letter_idx, acc = table[pc]
    ks_map = key_signature_map(key_fifths)
    # 若目標音剛好吻合調號（例如 4♯ 中的 C#），不需額外臨時記號
    if acc != ks_map[letter_idx]:
        # 嘗試檢查相鄰等音是否剛好吻合調號
        for cand_l in range(7):
            cand_pc = (_LETTER_SEMITONES[cand_l] + ks_map[cand_l]) % 12
            if cand_pc == pc:
                # 處理跨八度邊界 (B# / Cb)
                cand_oct = octave
                if cand_l == 6 and ks_map[cand_l] == 1 and pc == 0:
                    cand_oct -= 1
                elif cand_l == 0 and ks_map[cand_l] == -1 and pc == 11:
                    cand_oct += 1
                letter_idx, acc, octave = cand_l, ks_map[cand_l], cand_oct
                break

    abs_diatonic = octave * 7 + letter_idx
    if clef == "bass":
        base_diatonic = 2 * 7 + 4  # G2 = 18
    elif clef == "alto":
        base_diatonic = 3 * 7 + 3  # F3 = 24（第 3 線 = C4）
    elif clef == "tenor":
        base_diatonic = 3 * 7 + 1  # D3 = 22（第 4 線 = C4）
    else:
        base_diatonic = 4 * 7 + 2  # E4 = 30
    step = abs_diatonic - base_diatonic
    disp_acc = 0 if acc == ks_map[letter_idx] else (2 if acc == 0 else acc)  # 2 表示還原記號 ♮
    return step, disp_acc


@dataclass
class _SymEvent:
    local_beat: float
    duration_beats: float
    midi_notes: List[int] = field(default_factory=list)
    is_rest: bool = False
    is_grace: bool = False
    is_dotted: bool = False
    beam_count: int = 0
    note_type: str = ""
    articulation: str = ""
    midi_velocity: Optional[int] = None
    slur_start: bool = False
    slur_end: bool = False
    is_hidden: bool = False
    force_hollow: bool = False
    tremolo_alt_notes: List[int] = field(default_factory=list)


@dataclass
class _SymPart:
    name: str = ""
    clef: str = "treble"
    hand: str = ""
    timbre: str = ""
    brace_group: int = -1


@dataclass
class _SymMeasure:
    measure_number: int
    duration_beats: float
    rh_events: List[_SymEvent] = field(default_factory=list)
    lh_events: List[_SymEvent] = field(default_factory=list)
    part_events: List[List[_SymEvent]] = field(default_factory=list)
    repeat_start: bool = False
    repeat_end: bool = False
    time_sig: str = ""


@dataclass
class _SymScore:
    title: str = ""
    composer: str = ""
    time_sig: str = "4/4"
    beats_per_measure: float = 4.0
    bpm: int = 96
    tempo_text: str = ""
    has_explicit_bpm: bool = False
    key_fifths: int = 0
    is_grand_staff: bool = False
    parts: List[_SymPart] = field(default_factory=list)
    measures: List[_SymMeasure] = field(default_factory=list)
    directives: List[ExpressionDirective] = field(default_factory=list)


def _guess_instrument_timbre(part_name: str, clef: str = "") -> str:
    """依樂器聲部名稱自動對應內建 SoundFont 真實樂器音色（支援繁簡中文與英/義/德/法文）"""
    _, imb = guess_instrument_from_text(part_name or "", clef=clef)
    return imb


def _duration_to_meta(dur_beats: float, is_rest: bool = False, is_grace: bool = False) -> Tuple[str, bool, int, bool]:
    """將拍數轉為 (中文音符名稱, is_hollow, beam_count, is_dotted)"""
    if is_grace:
        return "裝飾音 (倚音)", False, 2, False
    if is_rest:
        if dur_beats >= 3.5:
            return "全休止符", True, 0, False
        if dur_beats >= 1.75:
            return "二分休止符", True, 0, False
        if dur_beats >= 0.85:
            return "四分休止符", False, 0, False
        return "八分休止符", False, 1, False

    if dur_beats >= 3.5:
        return "全音符 (1/1)", True, 0, False
    if dur_beats >= 2.6:
        return "附點二分音符 (3/4)", True, 0, True
    if dur_beats >= 1.75:
        return "二分音符 (1/2)", True, 0, False
    if dur_beats >= 1.35:
        return "附點四分音符 (3/8)", False, 0, True
    if dur_beats >= 0.85:
        return "四分音符 (1/4)", False, 0, False
    if dur_beats >= 0.68:
        return "附點八分音符 (3/16)", False, 1, True
    if dur_beats >= 0.30:
        if 0.30 <= dur_beats <= 0.38:
            return "八分三連音 (1/3拍)", False, 1, False
        return "八分音符 (1/8)", False, 1, False
    return "十六分音符 (1/16)", False, 2, False


def _merge_simultaneous_events(raw_list: List[_SymEvent]) -> List[_SymEvent]:
    """將同一手於完全相同起拍點 (Δbeat <= 0.02) 之多顆音符整合為單一和弦事件（同時保留各聲部獨立起拍音）"""
    if not raw_list:
        return []
    raw_list.sort(key=lambda e: (round(e.local_beat, 4), 0 if e.is_grace else 1, e.is_rest))
    merged: List[_SymEvent] = []
    for ev in raw_list:
        if ev.is_rest:
            merged.append(ev)
            continue
        if (
            merged
            and not merged[-1].is_rest
            and not ev.is_grace
            and not merged[-1].is_grace
            and merged[-1].is_hidden == ev.is_hidden
            and abs(merged[-1].local_beat - ev.local_beat) <= 0.025
        ):
            # 若兩音起拍完全相同，合併為和弦並取較長時值作為代表（讓長音與短音都能完整發聲）
            prev = merged[-1]
            prev.midi_notes = sorted(set(prev.midi_notes + ev.midi_notes))
            prev.duration_beats = max(prev.duration_beats, ev.duration_beats)
            if ev.articulation:
                arts = [a for a in (prev.articulation.split(",") + ev.articulation.split(",")) if a]
                prev.articulation = ",".join(dict.fromkeys(arts))
            if ev.midi_velocity is not None:
                prev.midi_velocity = max(prev.midi_velocity or 0, ev.midi_velocity)
            if ev.slur_start:
                prev.slur_start = True
            if ev.slur_end:
                prev.slur_end = True
            prev.is_hidden = prev.is_hidden and ev.is_hidden
            if ev.force_hollow:
                prev.force_hollow = True
        else:
            merged.append(ev)
    # 若小節內已有實體音符，過濾與實體音符完全重疊的多聲部休止符
    has_notes = any(not e.is_rest for e in merged)
    if has_notes:
        note_beats = [e.local_beat for e in merged if not e.is_rest]
        merged = [
            e for e in merged
            if (not e.is_rest) or all(abs(e.local_beat - nb) > 0.05 for nb in note_beats)
        ]
    return _refine_tremolos_and_grace_runs(merged)


def _refine_tremolos_and_grace_runs(evs: List[_SymEvent]) -> List[_SymEvent]:
    """通用後處理（所有 .mscz / MusicXML 通用）：
    1. 將隱藏實奏聲部中連續快速交替之雙和弦（>=4 顆、每顆 <= 0.16 拍）合併為單一高頻震音事件（~24 Hz 真實震音），
       徹底解決 32 分音符在慢板下聽起來像慢速「叮咚叮咚」的問題。
    2. 將同一拍點前連續多顆裝飾音 (grace32/grace16/acciaccatura) 以俐落間距（~0.035 拍 ≈ 30ms）依序排在主音之前，
       並濾除其前方重複之慢速隱藏連音實奏聲部，讓裝飾音輕快俐落。
    """
    if not evs:
        return evs

    # 1. 偵測並合併隱藏雙和弦震音區段
    hidden_notes = [e for e in evs if e.is_hidden and not e.is_rest and e.midi_notes]
    other_evs = [e for e in evs if not (e.is_hidden and not e.is_rest and e.midi_notes)]

    refined_hidden: List[_SymEvent] = []
    i = 0
    n_h = len(hidden_notes)
    while i < n_h:
        e0 = hidden_notes[i]
        if (
            i + 3 < n_h
            and e0.duration_beats <= 0.16
            and hidden_notes[i + 1].duration_beats <= 0.16
            and e0.midi_notes != hidden_notes[i + 1].midi_notes
        ):
            ca = e0.midi_notes
            cb = hidden_notes[i + 1].midi_notes
            j = i + 2
            while j < n_h:
                ej = hidden_notes[j]
                exp_c = ca if ((j - i) % 2 == 0) else cb
                prev_end = hidden_notes[j - 1].local_beat + hidden_notes[j - 1].duration_beats
                if (
                    ej.midi_notes == exp_c
                    and ej.duration_beats <= 0.16
                    and abs(ej.local_beat - prev_end) <= 0.04
                ):
                    j += 1
                else:
                    break
            if j - i >= 4:
                last_e = hidden_notes[j - 1]
                span = max(0.25, (last_e.local_beat + last_e.duration_beats) - e0.local_beat)
                refined_hidden.append(
                    _SymEvent(
                        local_beat=e0.local_beat,
                        duration_beats=span,
                        midi_notes=list(ca),
                        tremolo_alt_notes=list(cb),
                        articulation="震音 (Tremolo)",
                        is_hidden=True,
                        midi_velocity=e0.midi_velocity,
                    )
                )
                i = j
                continue
        refined_hidden.append(e0)
        i += 1

    # 2. 將同一拍點前連續裝飾音以俐落快速間距 (~0.035 拍 ≈ 30~35ms) 依序排在主音之前
    grace_anchor_beats: List[float] = []
    out_other: List[_SymEvent] = []
    idx = 0
    n_o = len(other_evs)
    while idx < n_o:
        if other_evs[idx].is_grace and not other_evs[idx].is_rest:
            g_start = idx
            anchor_b = other_evs[idx].local_beat
            while (
                idx < n_o
                and other_evs[idx].is_grace
                and not other_evs[idx].is_rest
                and abs(other_evs[idx].local_beat - anchor_b) <= 0.025
            ):
                idx += 1
            run = other_evs[g_start:idx]
            k_g = len(run)
            step = min(0.065, 0.26 / max(1, k_g))
            grace_anchor_beats.append(anchor_b)
            for gi, gev in enumerate(run):
                offset = (k_g - gi) * step
                gev.local_beat = max(0.0, anchor_b - offset)
                gev.duration_beats = step * 1.15
                out_other.append(gev)
        else:
            out_other.append(other_evs[idx])
            idx += 1

    # 若主音前已有可見裝飾音群，濾除緊鄰其前方之慢速隱藏連音重複實奏（非震音），避免重複且拖慢裝飾音
    if grace_anchor_beats and refined_hidden:
        filtered_hidden: List[_SymEvent] = []
        for he in refined_hidden:
            if not he.tremolo_alt_notes and any((ab - 0.65) <= he.local_beat <= (ab + 0.05) for ab in grace_anchor_beats):
                continue
            filtered_hidden.append(he)
        refined_hidden = filtered_hidden

    combined = out_other + refined_hidden
    combined.sort(key=lambda e: (round(e.local_beat, 4), 0 if e.is_grace else 1, e.is_rest))
    return combined


class SymbolicScoreLoader:
    """載入 MusicXML / MuseScore (.mscz/.mscx) / MIDI 並渲染為高解析大譜表樂譜頁面與 ScoreAnalysis"""

    PAGE_W = 1654
    PAGE_H = 2339

    @classmethod
    def is_symbolic_file(cls, file_path: str) -> bool:
        return os.path.splitext(file_path)[1].lower() in SUPPORTED_SYMBOLIC_EXTS

    @classmethod
    def parse(cls, file_path: str) -> Tuple[_SymScore, str]:
        """僅解析符號樂譜資料結構（供視窗縮放時免重讀檔案快速重新排版）"""
        ext = os.path.splitext(file_path)[1].lower()
        if ext in (".mscz", ".mscx"):
            sym = cls._parse_musescore(file_path)
        elif ext in (".musicxml", ".xml", ".mxl"):
            sym = cls._parse_musicxml(file_path)
        elif ext in (".mid", ".midi"):
            sym = cls._parse_midi(file_path)
        else:
            raise ValueError(f"不支援的符號樂譜格式：{ext}")

        if not sym.measures:
            raise ValueError("檔案中未找到任何可播放的小節或音符。")
        return sym, ext.lstrip(".")

    @classmethod
    def render(
        cls,
        sym: _SymScore,
        source_format: str,
        page_width: Optional[int] = None,
        measures_per_line: Optional[int] = None,
    ) -> Tuple[List[np.ndarray], ScoreAnalysis]:
        """依指定目標畫布寬度或固定每行小節數將已解析的 _SymScore 動態排版渲染為高解析頁面與 ScoreAnalysis"""
        return cls._render_and_build_analysis(
            sym,
            source_format=source_format,
            page_width=page_width,
            measures_per_line=measures_per_line,
        )

    @classmethod
    def load(
        cls,
        file_path: str,
        page_width: Optional[int] = None,
        measures_per_line: Optional[int] = None,
    ) -> Tuple[List[np.ndarray], ScoreAnalysis]:
        """解析符號樂譜並回傳 (高解析 RGB 頁面陣列清單, 完整 ScoreAnalysis)"""
        sym, fmt = cls.parse(file_path)
        return cls._render_and_build_analysis(
            sym,
            source_format=fmt,
            page_width=page_width,
            measures_per_line=measures_per_line,
        )

    # ------------------------------------------------------------------
    # 1. MusicXML (.musicxml / .xml / .mxl) 解析（使用 music21）
    # ------------------------------------------------------------------
    @classmethod
    def _parse_musicxml(cls, file_path: str) -> _SymScore:
        import music21

        score = music21.converter.parse(file_path)
        sym = _SymScore()
        if score.metadata:
            sym.title = str(score.metadata.title or "")
            sym.composer = str(score.metadata.composer or "")
        if not sym.title:
            sym.title = os.path.splitext(os.path.basename(file_path))[0]

        # 拍號、調號與速度
        ts_list = list(score.recurse().getElementsByClass(music21.meter.TimeSignature))
        if ts_list:
            ts0 = ts_list[0]
            sym.time_sig = f"{ts0.numerator}/{ts0.denominator}"
            sym.beats_per_measure = max(1.0, float(ts0.barDuration.quarterLength))
        ks_list = list(score.recurse().getElementsByClass(music21.key.KeySignature))
        if ks_list:
            sym.key_fifths = int(ks_list[0].sharps)
        mm_list = list(score.recurse().getElementsByClass(music21.tempo.MetronomeMark))
        if mm_list:
            mm_txt0 = str(getattr(mm_list[0], "text", "") or "").strip()
            if mm_txt0:
                sym.tempo_text = mm_txt0[:24]
            bpm_val = mm_list[0].getQuarterBPM()
            if bpm_val and 25 <= bpm_val <= 280:
                sym.bpm = int(round(bpm_val))
                sym.has_explicit_bpm = True
            else:
                inferred = parse_tempo_marking(mm_txt0)
                if inferred:
                    sym.bpm = inferred
                    sym.has_explicit_bpm = True

        parts = list(score.parts)
        if not parts:
            parts = [score]
        parts = parts[:8]  # 單系統上限 8 行確保 A4 譜面清晰可讀

        n_parts = len(parts)
        sym.is_grand_staff = n_parts >= 2

        # 偵測各聲部名稱、譜號與樂器音色（支援 2 行鋼琴大譜表及 3~8 行多種樂器重奏總譜！）
        raw_part_names = [str(getattr(pt, "partName", "") or "").strip() for pt in parts]
        is_piano_two = (
            n_parts == 2
            and (
                not any(raw_part_names)
                or all(("piano" in nm.lower() or "rh" in nm.lower() or "lh" in nm.lower() or "鋼琴" in nm or nm == "") for nm in raw_part_names)
            )
        )
        sym_parts: List[_SymPart] = []
        part_measures_list: List[list] = []
        for p_i, pt in enumerate(parts):
            ms_p = list(pt.getElementsByClass(music21.stream.Measure))
            part_measures_list.append(ms_p)
            clefs_p = list(pt.recurse().getElementsByClass(music21.clef.Clef))
            clef_str = "bass" if (is_piano_two and p_i == 1) else "treble"
            if clefs_p:
                c0 = clefs_p[0]
                c_name = (getattr(c0, "name", "") or "").lower()
                c_sign = (getattr(c0, "sign", "") or "").upper()
                c_line = int(getattr(c0, "line", 0) or 0)
                if "bass" in c_name or c_sign == "F":
                    clef_str = "bass"
                elif "alto" in c_name or (c_sign == "C" and c_line == 3):
                    clef_str = "alto"
                elif "tenor" in c_name or (c_sign == "C" and c_line == 4):
                    clef_str = "tenor"
                else:
                    clef_str = "treble"
            if n_parts == 1:
                p_name, h_tag, imb = raw_part_names[0], "", _guess_instrument_timbre(raw_part_names[0])
            elif is_piano_two:
                p_name = "右手 RH" if p_i == 0 else "左手 LH"
                h_tag = "RH" if p_i == 0 else "LH"
                imb = "鋼琴"
            else:
                p_name = raw_part_names[p_i] or f"樂器 {p_i + 1}"
                h_tag = f"P{p_i + 1}"
                imb = _guess_instrument_timbre(p_name)
            sym_parts.append(_SymPart(name=p_name, clef=clef_str, hand=h_tag, timbre=imb))
        # 設定大括弧群組（僅針對鋼琴／鍵盤／豎琴等雙行大譜表樂器，不將小提琴與鋼琴包在一起）
        if is_piano_two:
            sym_parts[0].brace_group = 0
            sym_parts[1].brace_group = 0
        else:
            bg_id = 0
            pi_scan = 0
            while pi_scan < len(sym_parts) - 1:
                a_p, b_p = sym_parts[pi_scan], sym_parts[pi_scan + 1]
                same_kb = (
                    a_p.timbre == "鋼琴"
                    and b_p.timbre == "鋼琴"
                    and a_p.name.strip().lower() == b_p.name.strip().lower()
                )
                if same_kb:
                    a_p.brace_group = bg_id
                    b_p.brace_group = bg_id
                    bg_id += 1
                    pi_scan += 2
                else:
                    pi_scan += 1
        sym.parts = sym_parts

        # 收集 MusicXML 圓滑線 (Slur) 起訖音符 ID
        slur_start_ids: set = set()
        slur_end_ids: set = set()
        for sp_slur in score.recurse().getElementsByClass(music21.spanner.Slur):
            try:
                sp_first = sp_slur.getFirst()
                sp_last = sp_slur.getLast()
                if sp_first is not None and sp_last is not None and id(sp_first) != id(sp_last):
                    slur_start_ids.add(id(sp_first))
                    slur_end_ids.add(id(sp_last))
            except Exception:
                pass

        n_m = max((len(ml) for ml in part_measures_list), default=0)

        def _extract_m21_articulation(el) -> str:
            tags: List[str] = []
            for ex in getattr(el, "expressions", []) or []:
                if isinstance(ex, music21.expressions.Fermata):
                    tags.append("延長記號 (Fermata)")
                elif isinstance(ex, (music21.expressions.Trill, music21.expressions.Mordent, music21.expressions.Turn)):
                    tags.append("顫音 (tr)")
            for ar in getattr(el, "articulations", []) or []:
                if isinstance(ar, (music21.articulations.Staccato, music21.articulations.Staccatissimo)):
                    tags.append("跳音 (Staccato)")
                elif isinstance(ar, music21.articulations.Tenuto):
                    tags.append("保持音 (Tenuto)")
                elif isinstance(ar, (music21.articulations.Accent, music21.articulations.StrongAccent)):
                    tags.append("重音 (Accent)")
            return ",".join(dict.fromkeys(tags))

        def extract_measure_events(m_obj) -> List[_SymEvent]:
            if m_obj is None:
                return []
            evs: List[_SymEvent] = []
            voices = list(m_obj.voices)
            containers = voices if voices else [m_obj]
            for cont in containers:
                for el in cont.notesAndRests:
                    # 跳過連結線延續音（只發起音，避免重複發聲）
                    if getattr(el, "tie", None) is not None and el.tie.type in ("stop", "continue"):
                        continue
                    dur_q = float(el.quarterLength)
                    is_grace = dur_q <= 1e-6 or bool(getattr(el.duration, "isGrace", False))
                    if is_grace:
                        dur_q = 0.16
                    off_q = float(el.offset)
                    art_s = _extract_m21_articulation(el)
                    is_sl_s = id(el) in slur_start_ids
                    is_sl_e = id(el) in slur_end_ids
                    if el.isRest:
                        evs.append(_SymEvent(local_beat=off_q, duration_beats=dur_q, is_rest=True, articulation=art_s))
                    elif el.isChord:
                        mids = sorted({int(p.midi) for p in el.pitches if 21 <= p.midi <= 108})
                        if mids:
                            evs.append(
                                _SymEvent(
                                    local_beat=off_q,
                                    duration_beats=dur_q,
                                    midi_notes=mids,
                                    is_grace=is_grace,
                                    articulation=art_s,
                                    slur_start=is_sl_s,
                                    slur_end=is_sl_e,
                                )
                            )
                    else:
                        mv = int(el.pitch.midi)
                        if 21 <= mv <= 108:
                            evs.append(
                                _SymEvent(
                                    local_beat=off_q,
                                    duration_beats=dur_q,
                                    midi_notes=[mv],
                                    is_grace=is_grace,
                                    articulation=art_s,
                                    slur_start=is_sl_s,
                                    slur_end=is_sl_e,
                                )
                            )
            return _merge_simultaneous_events(evs)

        measure_beat_map: Dict[int, float] = {}
        part_index_by_measure_id: Dict[int, int] = {}
        beat_cursor = 0.0

        if n_m > 0:
            for idx in range(n_m):
                p_evs_per_part = [
                    extract_measure_events(part_measures_list[p_i][idx] if idx < len(part_measures_list[p_i]) else None)
                    for p_i in range(n_parts)
                ]
                m_dur = sym.beats_per_measure
                rm0 = part_measures_list[0][idx] if idx < len(part_measures_list[0]) else None
                if rm0 is not None:
                    # 若弱起小節實際內容拍數明顯小於整小節拍數（如 1 拍弱起），保留真實弱起拍長！
                    dur_obj = float(getattr(rm0.duration, "quarterLength", 0.0) or 0.0)
                    bar_q = float(rm0.barDuration.quarterLength) if rm0.barDuration else sym.beats_per_measure
                    if 0.25 <= dur_obj < bar_q - 0.1:
                        m_dur = dur_obj
                    elif bar_q > 0:
                        m_dur = bar_q
                rep_s = False
                rep_e = False
                for p_i in range(n_parts):
                    pm_obj = part_measures_list[p_i][idx] if idx < len(part_measures_list[p_i]) else None
                    if pm_obj is None:
                        continue
                    measure_beat_map[id(pm_obj)] = beat_cursor
                    part_index_by_measure_id[id(pm_obj)] = p_i
                    for rep_b in pm_obj.getElementsByClass(music21.bar.Repeat):
                        d_dir = (getattr(rep_b, "direction", "") or "").lower()
                        if d_dir == "start":
                            rep_s = True
                        elif d_dir == "end":
                            rep_e = True
                    # 擷取強弱記號 (pp, p, mp, mf, f, ff, sfz, fp...)
                    for dyn_el in pm_obj.recurse().getElementsByClass(music21.dynamics.Dynamic):
                        d_val = str(getattr(dyn_el, "value", "") or "").strip()
                        b_off = beat_cursor + float(dyn_el.getOffsetInHierarchy(pm_obj))
                        for k_d, l_d, v_d in parse_all_expressions_from_text(d_val):
                            sym.directives.append(
                                ExpressionDirective(
                                    kind=k_d,
                                    beat_start=b_off,
                                    label=l_d,
                                    staff_index=p_i,
                                    value=v_d,
                                )
                            )
                    # 擷取曲中換速 MetronomeMark（第 2 小節起）
                    if idx >= 1:
                        for mm_el in pm_obj.recurse().getElementsByClass(music21.tempo.MetronomeMark):
                            mm_bpm = None
                            try:
                                if mm_el.number is not None:
                                    mm_bpm = float(mm_el.getQuarterBPM())
                            except Exception:
                                mm_bpm = None
                            mm_txt = str(getattr(mm_el, "text", "") or "").strip()
                            if mm_bpm is None and mm_txt:
                                mm_bpm = parse_tempo_marking(mm_txt)
                            if mm_bpm and 28 <= mm_bpm <= 260:
                                b_off = beat_cursor + float(mm_el.getOffsetInHierarchy(pm_obj))
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind="tempo_abs",
                                        beat_start=b_off,
                                        label=mm_txt[:18] if mm_txt else f"♩={int(round(mm_bpm))}",
                                        staff_index=p_i,
                                        value=float(mm_bpm),
                                    )
                                )
                    # 擷取義大利文速度與文字表情 (Adagio sostenuto, sempre pianissimo, cresc., dim., accel., rit., a tempo...)
                    for te_el in pm_obj.recurse().getElementsByClass(music21.expressions.TextExpression):
                        txt_c = str(getattr(te_el, "content", "") or "").strip()
                        if not txt_c:
                            continue
                        b_off = beat_cursor + float(te_el.getOffsetInHierarchy(pm_obj))
                        t_bpm = parse_tempo_marking(txt_c)
                        if t_bpm:
                            if not sym.has_explicit_bpm and idx <= 1:
                                sym.bpm = t_bpm
                                sym.has_explicit_bpm = True
                            elif idx >= 1:
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind="tempo_abs",
                                        beat_start=b_off,
                                        label=txt_c[:18],
                                        staff_index=p_i,
                                        value=float(t_bpm),
                                    )
                                )
                        for k_t, l_t, v_t in parse_all_expressions_from_text(txt_c):
                            sym.directives.append(
                                ExpressionDirective(
                                    kind=k_t,
                                    beat_start=b_off,
                                    label=l_t,
                                    staff_index=p_i,
                                    value=v_t,
                                )
                            )
                # 記錄本小節生效拍號（支援曲中換拍號）
                m_ts_str = getattr(sym, "_cur_ts_str", sym.time_sig)
                try:
                    pm0 = part_measures_list[0][idx] if idx < len(part_measures_list[0]) else None
                    if pm0 is not None:
                        ts_list_m = list(pm0.recurse().getElementsByClass(music21.meter.TimeSignature))
                        if ts_list_m:
                            m_ts_str = ts_list_m[0].ratioString
                            sym._cur_ts_str = m_ts_str
                except Exception:
                    pass
                sym.measures.append(
                    _SymMeasure(
                        measure_number=idx + 1,
                        duration_beats=m_dur,
                        rh_events=p_evs_per_part[0] if n_parts >= 1 else [],
                        lh_events=p_evs_per_part[1] if n_parts >= 2 else [],
                        part_events=p_evs_per_part,
                        repeat_start=rep_s,
                        repeat_end=rep_e,
                        time_sig=m_ts_str,
                    )
                )
                beat_cursor += m_dur

            # 擷取漸強 / 漸弱開口線 (<wedge type="crescendo" / "diminuendo"/>)
            for w_sp in score.recurse().getElementsByClass(music21.dynamics.DynamicWedge):
                try:
                    f_el = w_sp.getFirst()
                    l_el = w_sp.getLast()
                    if f_el is None or l_el is None:
                        continue
                    mf = f_el.getContextByClass(music21.stream.Measure)
                    ml = l_el.getContextByClass(music21.stream.Measure)
                    if mf is None or ml is None or id(mf) not in measure_beat_map or id(ml) not in measure_beat_map:
                        continue
                    b0 = measure_beat_map[id(mf)] + float(f_el.getOffsetInHierarchy(mf))
                    b1 = (
                        measure_beat_map[id(ml)]
                        + float(l_el.getOffsetInHierarchy(ml))
                        + float(getattr(l_el, "quarterLength", 0.0) or 0.0)
                    )
                    w_type = str(getattr(w_sp, "type", "") or "").lower()
                    w_kind = "dim" if ("dim" in w_type or "decresc" in w_type) else "cresc"
                    w_lbl = ">" if w_kind == "dim" else "<"
                    sym.directives.append(
                        ExpressionDirective(
                            kind=w_kind,
                            beat_start=b0,
                            beat_end=max(b0 + 0.25, b1),
                            label=w_lbl,
                            staff_index=part_index_by_measure_id.get(id(mf), 0),
                        )
                    )
                except Exception:
                    continue
        else:
            # 無小節容器時依拍數自動切小節
            sym = cls._slice_flat_music21_stream(score, sym)

        return sym

    @classmethod
    def _slice_flat_music21_stream(cls, score, sym: _SymScore) -> _SymScore:
        import music21

        parts = list(score.parts) or [score]
        rh_all: List[Tuple[float, float, List[int]]] = []
        lh_all: List[Tuple[float, float, List[int]]] = []
        if len(parts) >= 2:
            sym.is_grand_staff = True
            for el in parts[0].flatten().notes:
                mids = [int(p.midi) for p in el.pitches] if el.isChord else [int(el.pitch.midi)]
                rh_all.append((float(el.offset), max(0.12, float(el.quarterLength)), mids))
            for el in parts[1].flatten().notes:
                mids = [int(p.midi) for p in el.pitches] if el.isChord else [int(el.pitch.midi)]
                lh_all.append((float(el.offset), max(0.12, float(el.quarterLength)), mids))
        else:
            all_mids = []
            for el in parts[0].flatten().notes:
                mids = [int(p.midi) for p in el.pitches] if el.isChord else [int(el.pitch.midi)]
                all_mids.extend(mids)
            has_bass = any(m < 55 for m in all_mids) and any(m >= 62 for m in all_mids)
            sym.is_grand_staff = has_bass
            for el in parts[0].flatten().notes:
                mids = [int(p.midi) for p in el.pitches] if el.isChord else [int(el.pitch.midi)]
                off = float(el.offset)
                dur = max(0.12, float(el.quarterLength))
                if has_bass:
                    rh_m = [m for m in mids if m >= 60]
                    lh_m = [m for m in mids if m < 60]
                    if rh_m:
                        rh_all.append((off, dur, rh_m))
                    if lh_m:
                        lh_all.append((off, dur, lh_m))
                else:
                    rh_all.append((off, dur, mids))

        max_beat = 0.0
        for off, dur, _ in rh_all + lh_all:
            max_beat = max(max_beat, off + dur)
        bpm_len = max(1.0, sym.beats_per_measure)
        n_m = max(1, int(math.ceil(max_beat / bpm_len)))
        measures = [_SymMeasure(measure_number=i + 1, duration_beats=bpm_len) for i in range(n_m)]
        for off, dur, mids in rh_all:
            mi = min(n_m - 1, max(0, int(off // bpm_len)))
            measures[mi].rh_events.append(_SymEvent(local_beat=off - mi * bpm_len, duration_beats=dur, midi_notes=sorted(set(mids))))
        for off, dur, mids in lh_all:
            mi = min(n_m - 1, max(0, int(off // bpm_len)))
            measures[mi].lh_events.append(_SymEvent(local_beat=off - mi * bpm_len, duration_beats=dur, midi_notes=sorted(set(mids))))
        for m in measures:
            m.rh_events = _merge_simultaneous_events(m.rh_events)
            m.lh_events = _merge_simultaneous_events(m.lh_events)
        sym.measures = measures
        return sym

    # ------------------------------------------------------------------
    # 2. MIDI (.mid / .midi) 解析（使用 mido 精準解讀多軌鋼琴）
    # ------------------------------------------------------------------
    @classmethod
    def _parse_midi(cls, file_path: str) -> _SymScore:
        import mido

        mid = mido.MidiFile(file_path)
        tpb = max(1, int(mid.ticks_per_beat))
        sym = _SymScore(title=os.path.splitext(os.path.basename(file_path))[0])

        # 解析所有音軌之音符 (start_beat, dur_beat, midi_pitch, velocity)
        track_notes: List[List[Tuple[float, float, int, int]]] = []
        found_tempo = False
        found_ts = False
        found_ks = False
        key_name_to_fifths = {
            "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
            "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7,
            "Am": 0, "Em": 1, "Bm": 2, "F#m": 3, "C#m": 4, "G#m": 5, "D#m": 6, "A#m": 7,
            "Dm": -1, "Gm": -2, "Cm": -3, "Fm": -4, "Bbm": -5, "Ebm": -6, "Abm": -7,
        }

        for tr in mid.tracks:
            abs_tick = 0
            active: Dict[Tuple[int, int], Tuple[int, int]] = {}
            notes_in_tr: List[Tuple[float, float, int, int]] = []
            for msg in tr:
                abs_tick += msg.time
                if msg.is_meta:
                    if msg.type == "set_tempo" and not found_tempo:
                        bpm_v = mido.tempo2bpm(msg.tempo)
                        if 25 <= bpm_v <= 280:
                            sym.bpm = int(round(bpm_v))
                            sym.has_explicit_bpm = True
                            found_tempo = True
                    elif msg.type == "time_signature" and not found_ts:
                        sym.time_sig = f"{msg.numerator}/{msg.denominator}"
                        sym.beats_per_measure = max(1.0, float(msg.numerator) * (4.0 / float(msg.denominator)))
                        found_ts = True
                    elif msg.type == "key_signature" and not found_ks:
                        sym.key_fifths = key_name_to_fifths.get(str(msg.key), 0)
                        found_ks = True
                elif msg.type == "note_on" and msg.velocity > 0:
                    key_nc = (getattr(msg, "channel", 0), msg.note)
                    if key_nc not in active:
                        active[key_nc] = (abs_tick, int(msg.velocity))
                elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                    key_nc = (getattr(msg, "channel", 0), msg.note)
                    st_info = active.pop(key_nc, None)
                    if st_info is not None and 21 <= msg.note <= 108:
                        st_tick, st_vel = st_info
                        st_b = st_tick / float(tpb)
                        dur_b = max(0.10, (abs_tick - st_tick) / float(tpb))
                        notes_in_tr.append((st_b, dur_b, int(msg.note), st_vel))
            if notes_in_tr:
                track_notes.append(notes_in_tr)

        if not track_notes:
            raise ValueError("MIDI 檔案中沒有音符資料。")

        rh_raw: List[Tuple[float, float, int, int]] = []
        lh_raw: List[Tuple[float, float, int, int]] = []
        if len(track_notes) >= 2:
            # 依平均音高排序，較高音軌為右手、較低音軌為左手
            sorted_trs = sorted(track_notes, key=lambda lst: float(np.mean([n[2] for n in lst])), reverse=True)
            rh_raw = sorted_trs[0]
            for tr_l in sorted_trs[1:]:
                lh_raw.extend(tr_l)
            sym.is_grand_staff = True
        else:
            pitches = [n[2] for n in track_notes[0]]
            if min(pitches) < 55 and max(pitches) >= 62:
                sym.is_grand_staff = True
                for st_b, dur_b, p, vel in track_notes[0]:
                    if p >= 60:
                        rh_raw.append((st_b, dur_b, p, vel))
                    else:
                        lh_raw.append((st_b, dur_b, p, vel))
            else:
                sym.is_grand_staff = False
                rh_raw = track_notes[0]

        max_b = max((st + du for st, du, _, _ in rh_raw + lh_raw), default=sym.beats_per_measure)
        bpm_len = max(1.0, sym.beats_per_measure)
        n_m = max(1, int(math.ceil(max_b / bpm_len)))
        measures = [_SymMeasure(measure_number=i + 1, duration_beats=bpm_len) for i in range(n_m)]

        for st_b, dur_b, p, vel in rh_raw:
            mi = min(n_m - 1, max(0, int(st_b // bpm_len)))
            measures[mi].rh_events.append(
                _SymEvent(local_beat=st_b - mi * bpm_len, duration_beats=dur_b, midi_notes=[p], midi_velocity=vel)
            )
        for st_b, dur_b, p, vel in lh_raw:
            mi = min(n_m - 1, max(0, int(st_b // bpm_len)))
            measures[mi].lh_events.append(
                _SymEvent(local_beat=st_b - mi * bpm_len, duration_beats=dur_b, midi_notes=[p], midi_velocity=vel)
            )

        for m in measures:
            m.rh_events = _merge_simultaneous_events(m.rh_events)
            m.lh_events = _merge_simultaneous_events(m.lh_events)

        sym.measures = measures
        return sym

    # ------------------------------------------------------------------
    # 3. MuseScore (.mscz / .mscx) 原生 XML 解析（相容 MuseScore 3 & 4，免安裝 MuseScore）
    # ------------------------------------------------------------------
    @classmethod
    def _parse_musescore(cls, file_path: str) -> _SymScore:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".mscz":
            with zipfile.ZipFile(file_path, "r") as zf:
                mscx_names = [n for n in zf.namelist() if n.lower().endswith(".mscx")]
                if not mscx_names:
                    raise ValueError("無效的 .mscz 檔案：壓縮檔內找不到 .mscx 樂譜 XML。")
                xml_bytes = zf.read(mscx_names[0])
            root = ET.fromstring(xml_bytes)
        else:
            root = ET.parse(file_path).getroot()

        score_el = root.find("Score")
        if score_el is None:
            score_el = root

        sym = _SymScore(title=os.path.splitext(os.path.basename(file_path))[0])
        for meta in score_el.findall("metaTag"):
            name = meta.attrib.get("name", "")
            val = (meta.text or "").strip()
            if name == "workTitle" and val:
                sym.title = val
            elif name == "composer" and val:
                sym.composer = val

        # 尋找實際含 <Measure> 的 <Staff id="...">（跳過 <Part> 內的結構宣告 <Staff>）
        music_staves = [st for st in score_el.findall("Staff") if st.find("Measure") is not None]
        if not music_staves:
            raise ValueError("MuseScore 檔案內未找到任何樂譜小節。")

        sym.is_grand_staff = len(music_staves) >= 2
        dur_map = {
            "long": 16.0, "breve": 8.0, "whole": 4.0, "half": 2.0,
            "quarter": 1.0, "eighth": 0.5, "16th": 0.25, "32nd": 0.125, "64th": 0.0625,
            "measure": -1.0,
        }

        m_time_sigs: List[str] = []
        m_durations: List[float] = []

        # 跨聲部預掃描每個小節的 <TimeSig>：部分 .mscz 總譜（如獨奏休止時）僅於伴奏聲部標示換拍號（如 4/4 -> 2/4），
        # 須跨全部聲部合併，確保主拍號與小節長度在所有聲部 100% 同步切換！
        global_ts_by_measure: Dict[int, Tuple[int, int]] = {}
        for st_scan in music_staves:
            for m_scan_i, m_scan_el in enumerate(st_scan.findall("Measure")):
                if m_scan_i in global_ts_by_measure:
                    continue
                ts_el = m_scan_el.find(".//TimeSig")
                if ts_el is not None:
                    sn, sd = ts_el.findtext("sigN"), ts_el.findtext("sigD")
                    if sn and sd:
                        try:
                            nn_s, dd_s = int(sn), int(sd)
                            if nn_s > 0 and dd_s > 0:
                                global_ts_by_measure[m_scan_i] = (nn_s, dd_s)
                        except ValueError:
                            pass

        def parse_staff_measures(st_el, st_idx: int, is_primary: bool) -> List[List[_SymEvent]]:
            out_measures: List[List[_SymEvent]] = []
            open_hairpins: List[Tuple[str, str, float]] = []
            cur_ts_str = sym.time_sig
            cur_bar_beats = sym.beats_per_measure
            has_primary_ts = False
            has_primary_ks = False
            is_pizz = False
            running_beat = 0.0
            for m_idx, m_el in enumerate(st_el.findall("Measure")):
                m_evs: List[_SymEvent] = []
                if is_primary and m_idx in global_ts_by_measure:
                    nn_g, dd_g = global_ts_by_measure[m_idx]
                    cur_ts_str = f"{nn_g}/{dd_g}"
                    cur_bar_beats = max(1.0, float(nn_g) * (4.0 / float(dd_g)))
                    if not has_primary_ts:
                        sym.time_sig = cur_ts_str
                        sym.beats_per_measure = cur_bar_beats
                        has_primary_ts = True
                if not is_primary and m_idx < len(m_durations):
                    cur_bar_beats = m_durations[m_idx]
                    m_base_beat = sum(m_durations[:m_idx])
                else:
                    m_base_beat = running_beat
                voices = m_el.findall("voice")
                if not voices:
                    voices = [m_el]
                for v_el in voices:
                    cur_b = 0.0
                    tuplet_ratio = 1.0
                    tuplet_remaining = 0.0
                    pending_fermata = False
                    pending_slur_start = False
                    pending_slur_end = False
                    for child in list(v_el):
                        tag = child.tag
                        if tag == "KeySig" and is_primary and not has_primary_ks:
                            acc_el = child.find("concertKey")
                            if acc_el is None:
                                acc_el = child.find("accidental")
                            if acc_el is not None and acc_el.text:
                                try:
                                    sym.key_fifths = int(acc_el.text.strip())
                                    has_primary_ks = True
                                except ValueError:
                                    pass
                        elif tag == "TimeSig" and is_primary:
                            sig_n = child.findtext("sigN")
                            sig_d = child.findtext("sigD")
                            if sig_n and sig_d:
                                try:
                                    nn, dd = int(sig_n), int(sig_d)
                                    cur_ts_str = f"{nn}/{dd}"
                                    cur_bar_beats = max(1.0, float(nn) * (4.0 / float(dd)))
                                    if not has_primary_ts:
                                        sym.time_sig = cur_ts_str
                                        sym.beats_per_measure = cur_bar_beats
                                        has_primary_ts = True
                                except ValueError:
                                    pass
                        elif tag == "Tempo" and is_primary:
                            t_txt = child.findtext("tempo")
                            txt_node = child.find("text")
                            raw_t_lbl = ""
                            if txt_node is not None:
                                # 只取 <text> 內純文字節點，跳過 <sym>/<font>/<family> 等 MuseScore 格式標籤
                                pieces = [txt_node.text or ""]
                                for sub_n in list(txt_node):
                                    if sub_n.tag not in ("sym", "font", "family"):
                                        pieces.append("".join(sub_n.itertext()))
                                    if sub_n.tail:
                                        pieces.append(sub_n.tail)
                                raw_t_lbl = " ".join(p.strip() for p in pieces if p and p.strip()).strip()
                            if not sym.tempo_text and m_idx <= 1 and raw_t_lbl:
                                # 擷取純速度文字（如 Allegro、Andante），排除私用區音符字形與純數字
                                clean_lbl = re.sub(r"[\uE000-\uF8FF]", "", raw_t_lbl)
                                clean_lbl = re.sub(r"[\d.=()\[\]]+", "", clean_lbl).strip()
                                if clean_lbl and any(ch.isalpha() for ch in clean_lbl):
                                    sym.tempo_text = clean_lbl[:24]
                            got_num = False
                            parsed_bpm: Optional[float] = None
                            if t_txt:
                                try:
                                    bpm_v = float(t_txt) * 60.0
                                    if 20.0 <= bpm_v <= 300.0:
                                        parsed_bpm = bpm_v
                                        got_num = True
                                except ValueError:
                                    pass
                            if parsed_bpm is None:
                                inf_b = parse_tempo_marking(raw_t_lbl)
                                if inf_b:
                                    parsed_bpm = float(inf_b)
                            if parsed_bpm is not None:
                                is_vis0 = (child.findtext("visible") or "1").strip() == "0"
                                if not sym.has_explicit_bpm and m_idx == 0 and not is_vis0:
                                    sym.bpm = int(round(parsed_bpm))
                                    sym.has_explicit_bpm = True
                                elif m_idx >= 1 or cur_b > 0.01:
                                    eff_bpm = parsed_bpm
                                    if is_vis0:
                                        # 隱藏彈性速度標記（如華彩加速 184 BPM）保留加速效果，
                                        # 但避免 MuseScore 呼吸停頓用的極低隱藏速（20/32 BPM）拖慢後續正常拍子
                                        eff_bpm = max(float(sym.bpm) * 0.75, eff_bpm)
                                    clean_t = re.sub(r"[\uE000-\uF8FF]", "", raw_t_lbl).strip()
                                    if is_vis0 or not clean_t or clean_t.startswith("="):
                                        clean_t = f"♩={int(round(eff_bpm))}"
                                    b_pos = m_base_beat + cur_b
                                    # 若同一拍點有多個重複 <Tempo> 堆疊（MuseScore 彈性速度插件殘留舊值），
                                    # 保留第一個值（或以可見標記覆蓋隱藏標記），避免舊的慢速蓋掉新速度
                                    prev_same = next(
                                        (
                                            d for d in reversed(sym.directives)
                                            if d.kind == "tempo_abs" and abs(d.beat_start - b_pos) <= 1e-4
                                        ),
                                        None,
                                    )
                                    if prev_same is not None:
                                        if (not is_vis0) and prev_same.is_hidden:
                                            prev_same.value = eff_bpm
                                            prev_same.label = clean_t[:24]
                                            prev_same.is_hidden = False
                                    else:
                                        sym.directives.append(
                                            ExpressionDirective(
                                                kind="tempo_abs",
                                                beat_start=b_pos,
                                                label=clean_t[:24],
                                                staff_index=-1,
                                                value=eff_bpm,
                                                is_hidden=is_vis0,
                                            )
                                        )
                        elif tag == "Dynamic":
                            sub_d = (child.findtext("subtype") or "".join(child.itertext()) or "").strip()
                            for k_d, l_d, v_d in parse_all_expressions_from_text(sub_d):
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind=k_d,
                                        beat_start=m_base_beat + cur_b,
                                        label=l_d,
                                        staff_index=st_idx,
                                        value=v_d,
                                    )
                                )
                        elif tag in ("Expression", "StaffText", "SystemText", "PlayTechAnnotation"):
                            txt_el = child.find("text")
                            raw_txt = "".join((txt_el if txt_el is not None else child).itertext()).strip()
                            pt_type = (child.findtext("playTechType") or "").strip().lower()
                            low_rt = raw_txt.lower()
                            is_vis0_pt = (child.findtext("visible") or "1").strip() == "0"
                            if pt_type == "pizzicato" or ("pizz" in low_rt and "arco" not in low_rt):
                                is_pizz = True
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind="tech",
                                        beat_start=m_base_beat + cur_b,
                                        label="pizz.",
                                        staff_index=st_idx,
                                        is_hidden=is_vis0_pt,
                                    )
                                )
                            elif "arco" in low_rt or pt_type == "natural":
                                is_pizz = False
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind="tech",
                                        beat_start=m_base_beat + cur_b,
                                        label="arco",
                                        staff_index=st_idx,
                                        is_hidden=is_vis0_pt,
                                    )
                                )
                            if raw_txt:
                                inf_b = parse_tempo_marking(raw_txt)
                                if inf_b:
                                    if not sym.has_explicit_bpm and m_idx <= 1:
                                        sym.bpm = inf_b
                                        sym.has_explicit_bpm = True
                                    elif m_idx >= 1:
                                        sym.directives.append(
                                            ExpressionDirective(
                                                kind="tempo_abs",
                                                beat_start=m_base_beat + cur_b,
                                                label=raw_txt[:18],
                                                staff_index=st_idx,
                                                value=float(inf_b),
                                            )
                                        )
                                for k_t, l_t, v_t in parse_all_expressions_from_text(raw_txt):
                                    sym.directives.append(
                                        ExpressionDirective(
                                            kind=k_t,
                                            beat_start=m_base_beat + cur_b,
                                            label=l_t,
                                            staff_index=st_idx,
                                            value=v_t,
                                        )
                                    )
                        elif tag == "Fermata":
                            pending_fermata = True
                            sym.directives.append(
                                ExpressionDirective(
                                    kind="fermata",
                                    beat_start=m_base_beat + cur_b,
                                    label="𝄐",
                                    staff_index=st_idx,
                                )
                            )
                        elif tag == "Spanner" and child.attrib.get("type") == "HairPin":
                            hp_el = child.find("HairPin")
                            if hp_el is not None and child.find("prev") is None:
                                hp_sub = (hp_el.findtext("subtype") or "").strip().lower()
                                hp_kind = "dim" if (hp_sub in ("1", "3") or "dim" in hp_sub or "decresc" in hp_sub) else "cresc"
                                hp_lbl = (
                                    "<" if hp_sub in ("0", "cresc-hairpin", "")
                                    else (">" if hp_sub in ("1", "dim-hairpin") else ("dim." if hp_kind == "dim" else "cresc."))
                                )
                                b0 = m_base_beat + cur_b
                                loc_el = child.find("next/location")
                                if loc_el is not None:
                                    try:
                                        dm = int(loc_el.findtext("measures") or "0")
                                    except ValueError:
                                        dm = 0
                                    frac_s = (loc_el.findtext("fractions") or "0/1").strip()
                                    frac_b = 0.0
                                    if "/" in frac_s:
                                        try:
                                            fn, fd = frac_s.split("/", 1)
                                            frac_b = (float(fn) / max(1.0, float(fd))) * 4.0
                                        except ValueError:
                                            frac_b = 0.0
                                    b1 = b0 + dm * sym.beats_per_measure + frac_b
                                    sym.directives.append(
                                        ExpressionDirective(
                                            kind=hp_kind,
                                            beat_start=b0,
                                            beat_end=max(b0 + 0.25, b1),
                                            label=hp_lbl,
                                            staff_index=st_idx,
                                        )
                                    )
                                else:
                                    open_hairpins.append((hp_kind, hp_lbl, b0))
                            elif child.find("prev") is not None and open_hairpins:
                                hp_kind, hp_lbl, b0 = open_hairpins.pop(0)
                                b1 = max(b0 + 0.25, m_base_beat + cur_b)
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind=hp_kind,
                                        beat_start=b0,
                                        beat_end=b1,
                                        label=hp_lbl,
                                        staff_index=st_idx,
                                    )
                                )
                        elif tag == "Spanner" and child.attrib.get("type") == "Trill":
                            if child.find("prev") is None:
                                b0 = m_base_beat + cur_b
                                loc_el = child.find("next/location")
                                b1 = b0 + sym.beats_per_measure
                                if loc_el is not None:
                                    try:
                                        dm = int(loc_el.findtext("measures") or "0")
                                    except ValueError:
                                        dm = 0
                                    frac_s = (loc_el.findtext("fractions") or "0/1").strip()
                                    frac_b = 0.0
                                    if "/" in frac_s:
                                        try:
                                            fn, fd = frac_s.split("/", 1)
                                            frac_b = (float(fn) / max(1.0, float(fd))) * 4.0
                                        except ValueError:
                                            frac_b = 0.0
                                    b1 = max(b0 + 0.25, b0 + dm * sym.beats_per_measure + frac_b)
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind="trill",
                                        beat_start=b0,
                                        beat_end=b1,
                                        label="tr",
                                        staff_index=st_idx,
                                    )
                                )
                        elif tag == "Spanner" and child.attrib.get("type") == "Pedal":
                            if child.find("prev") is None:
                                b0 = m_base_beat + cur_b
                                loc_el = child.find("next/location")
                                b1 = b0 + 2.0
                                if loc_el is not None:
                                    try:
                                        dm = int(loc_el.findtext("measures") or "0")
                                    except ValueError:
                                        dm = 0
                                    frac_s = (loc_el.findtext("fractions") or "0/1").strip()
                                    frac_b = 0.0
                                    if "/" in frac_s:
                                        try:
                                            fn, fd = frac_s.split("/", 1)
                                            frac_b = (float(fn) / max(1.0, float(fd))) * 4.0
                                        except ValueError:
                                            frac_b = 0.0
                                    b1 = max(b0 + 0.5, b0 + dm * sym.beats_per_measure + frac_b)
                                sym.directives.append(
                                    ExpressionDirective(
                                        kind="pedal",
                                        beat_start=b0,
                                        beat_end=b1,
                                        label="Ped.",
                                        staff_index=st_idx,
                                    )
                                )
                        elif tag == "Tuplet":
                            nn = child.findtext("normalNotes")
                            an = child.findtext("actualNotes")
                            bd = child.findtext("baseNote")
                            if nn and an:
                                try:
                                    n_f, a_f = float(nn), float(an)
                                    if a_f > 0:
                                        tuplet_ratio = n_f / a_f
                                        base_q = dur_map.get(bd or "eighth", 0.5)
                                        tuplet_remaining = a_f * base_q
                                except ValueError:
                                    pass
                        elif tag == "endTuplet":
                            tuplet_ratio = 1.0
                            tuplet_remaining = 0.0
                        elif tag == "location":
                            # 支援 MuseScore 多聲部對齊位移 <location><fractions>a/b</fractions></location>
                            frac_txt = (child.findtext("fractions") or "").strip()
                            if "/" in frac_txt:
                                try:
                                    fn_s, fd_s = frac_txt.split("/", 1)
                                    fn_v, fd_v = float(fn_s), float(fd_s)
                                    if fd_v != 0:
                                        cur_b = max(0.0, cur_b + (fn_v / fd_v) * 4.0)
                                except ValueError:
                                    pass
                        elif tag == "Spanner" and child.attrib.get("type") == "Slur":
                            if child.find("prev") is None:
                                pending_slur_start = True
                            if child.find("next") is None:
                                pending_slur_end = True
                        elif tag in ("Chord", "Rest"):
                            dt_str = (child.findtext("durationType") or "quarter").strip()
                            base_d = dur_map.get(dt_str, 1.0)
                            if base_d < 0:
                                base_d = cur_bar_beats
                            dots = int(child.findtext("dots") or "0")
                            d_val = base_d
                            add_d = base_d * 0.5
                            for _ in range(dots):
                                d_val += add_d
                                add_d *= 0.5
                            if tuplet_remaining > 1e-6:
                                eff_d = d_val * tuplet_ratio
                                tuplet_remaining -= d_val
                                if tuplet_remaining <= 1e-4:
                                    tuplet_ratio = 1.0
                                    tuplet_remaining = 0.0
                            else:
                                eff_d = d_val

                            art_tags: List[str] = []
                            if pending_fermata:
                                art_tags.append("延長記號 (Fermata)")
                                pending_fermata = False
                            for art_el in child.findall("Articulation"):
                                sub_a = (art_el.findtext("subtype") or "").strip().lower()
                                if "fermata" in sub_a:
                                    art_tags.append("延長記號 (Fermata)")
                                    sym.directives.append(
                                        ExpressionDirective(
                                            kind="fermata",
                                            beat_start=m_base_beat + cur_b,
                                            label="𝄐",
                                            staff_index=st_idx,
                                        )
                                    )
                                elif "staccat" in sub_a:
                                    art_tags.append("跳音 (Staccato)")
                                elif "tenuto" in sub_a:
                                    art_tags.append("保持音 (Tenuto)")
                                elif any(k in sub_a for k in ("accent", "marcato", "sforzato")):
                                    art_tags.append("重音 (Accent)")
                                elif any(k in sub_a for k in ("plucked", "pizz", "plus")):
                                    art_tags.append("撥弦 (Pizzicato)")
                            if is_pizz and tag == "Chord":
                                art_tags.append("撥弦 (Pizzicato)")
                            art_joined = ",".join(dict.fromkeys(art_tags))

                            is_grace = any(
                                child.find(g_tag) is not None
                                for g_tag in (
                                    "appoggiatura",
                                    "acciaccatura",
                                    "grace4",
                                    "grace8",
                                    "grace16",
                                    "grace32",
                                    "grace8after",
                                    "grace16after",
                                    "grace32after",
                                )
                            )
                            if tag == "Rest":
                                rest_hidden = (child.findtext("visible") or "").strip() == "0"
                                m_evs.append(_SymEvent(local_beat=cur_b, duration_beats=eff_d, is_rest=True, articulation=art_joined, is_hidden=rest_hidden))
                                cur_b += eff_d
                            else:
                                mids: List[int] = []
                                note_els = child.findall("Note")
                                vis_flags: List[bool] = []
                                force_hollow = False
                                for n_el in note_els:
                                    if (n_el.findtext("play") or "").strip() == "0":
                                        continue
                                    # 忽略連結線的結束端
                                    is_tied_stop = False
                                    for sp_el in n_el.findall(".//Spanner"):
                                        if sp_el.attrib.get("type") == "Tie" and sp_el.find("prev") is not None:
                                            is_tied_stop = True
                                    if is_tied_stop:
                                        continue
                                    vis_flags.append((n_el.findtext("visible") or "").strip() != "0")
                                    if (n_el.findtext("headType") or "").strip().lower() in ("half", "whole"):
                                        force_hollow = True
                                    p_txt = n_el.findtext("pitch")
                                    if p_txt:
                                        try:
                                            mv = int(p_txt.strip())
                                            if 21 <= mv <= 108:
                                                mids.append(mv)
                                        except ValueError:
                                            pass
                                if mids:
                                    chord_hidden = (
                                        (child.findtext("visible") or "").strip() == "0"
                                        or (bool(vis_flags) and not any(vis_flags))
                                    )
                                    chord_sl_s = pending_slur_start
                                    chord_sl_e = pending_slur_end
                                    for sp_sl in child.findall("Spanner"):
                                        if sp_sl.attrib.get("type") == "Slur":
                                            if sp_sl.find("prev") is None:
                                                chord_sl_s = True
                                            if sp_sl.find("next") is None:
                                                chord_sl_e = True
                                    pending_slur_start = False
                                    pending_slur_end = False
                                    m_evs.append(
                                        _SymEvent(
                                            local_beat=cur_b,
                                            duration_beats=0.16 if is_grace else eff_d,
                                            midi_notes=sorted(set(mids)),
                                            is_grace=is_grace,
                                            is_dotted=(dots > 0),
                                            articulation=art_joined,
                                            slur_start=chord_sl_s,
                                            slur_end=chord_sl_e,
                                            is_hidden=chord_hidden,
                                            force_hollow=force_hollow,
                                        )
                                    )
                                if not is_grace:
                                    cur_b += eff_d
                if is_primary:
                    # 支援 MuseScore 弱起小節或不完整小節之 <Measure len="1/4"> 屬性（所有樂譜通用！）
                    eff_m_dur = cur_bar_beats
                    len_attr = (m_el.attrib.get("len") or "").strip()
                    if "/" in len_attr:
                        try:
                            ln_s, ld_s = len_attr.split("/", 1)
                            ln_f, ld_f = float(ln_s), float(ld_s)
                            if ln_f > 0 and ld_f > 0:
                                eff_m_dur = max(0.25, (ln_f / ld_f) * 4.0)
                        except ValueError:
                            pass
                    elif m_idx == 0 and m_evs:
                        max_end = max(e.local_beat + e.duration_beats for e in m_evs)
                        if 0.25 <= max_end < cur_bar_beats - 0.1:
                            eff_m_dur = max_end
                    m_time_sigs.append(cur_ts_str)
                    m_durations.append(eff_m_dur)
                    running_beat += eff_m_dur
                out_measures.append(_merge_simultaneous_events(m_evs))
            return out_measures

        # 讀取 <Part> 宣告的樂器名稱、預設譜號與大括弧群組（相容 1 行獨奏、2 行鋼琴與 3~8 行重奏總譜）
        staff_part_names: List[str] = []
        staff_part_clefs: List[str] = []
        staff_brace_groups: List[int] = []
        bg_counter = 0
        for p_el in score_el.findall("Part"):
            t_name = (p_el.findtext("trackName") or p_el.findtext("Instrument/longName") or "").strip()
            p_staves = p_el.findall("Staff")
            if p_staves:
                g_id = bg_counter if len(p_staves) >= 2 else -1
                if len(p_staves) >= 2:
                    bg_counter += 1
                for st_decl in p_staves:
                    staff_part_names.append(t_name)
                    dc = (st_decl.findtext("defaultClef") or st_decl.findtext("defaultConcertClef") or "").strip().upper()
                    staff_part_clefs.append(dc)
                    staff_brace_groups.append(g_id)
            else:
                staff_part_names.append(t_name)
                staff_part_clefs.append("")
                staff_brace_groups.append(-1)

        use_staves = music_staves[:8]
        n_st = len(use_staves)
        sym.is_grand_staff = n_st >= 2
        all_staff_lists = [parse_staff_measures(st_e, st_idx=i, is_primary=(i == 0)) for i, st_e in enumerate(use_staves)]

        # 解析每個小節是否有反覆記號 (<startRepeat/> / <endRepeat> / BarLine subtype)
        m_rep_starts: List[bool] = []
        m_rep_ends: List[bool] = []
        if use_staves:
            for m_el in use_staves[0].findall("Measure"):
                rs = m_el.find("startRepeat") is not None
                re_flag = m_el.find("endRepeat") is not None
                for bl in m_el.findall(".//BarLine"):
                    sub = (bl.findtext("subtype") or "").strip().lower()
                    if "start-repeat" in sub or sub == "startrepeat":
                        rs = True
                    if "end-repeat" in sub or sub == "endrepeat":
                        re_flag = True
                m_rep_starts.append(rs)
                m_rep_ends.append(re_flag)

        is_piano_two = (
            n_st == 2
            and (
                not any(staff_part_names[:2])
                or all(("piano" in nm.lower() or "鋼琴" in nm or nm == "") for nm in staff_part_names[:2])
            )
        )
        sym.parts = []
        for p_i in range(n_st):
            raw_nm = staff_part_names[p_i] if p_i < len(staff_part_names) else ""
            decl_c = staff_part_clefs[p_i] if p_i < len(staff_part_clefs) else ""
            bg_i = staff_brace_groups[p_i] if p_i < len(staff_brace_groups) else (-1 if not is_piano_two else 0)
            # 僅檢查該 Staff「第一小節開頭（首音之前）」是否有明確 <Clef>，絕不誤抓曲中第 40 小節的臨時換譜號！
            first_m_el = use_staves[p_i].find("Measure")
            if first_m_el is not None:
                v0 = first_m_el.find("voice")
                scan_parent = v0 if v0 is not None else first_m_el
                for ch_el in list(scan_parent):
                    if ch_el.tag in ("Chord", "Rest"):
                        break
                    if ch_el.tag == "Clef":
                        fc = (ch_el.findtext("concertClefType") or ch_el.findtext("transposingClefType") or "").strip().upper()
                        if fc:
                            decl_c = fc
                        break

            def _map_ms_clef(code_str: str, part_nm: str, fallback_mids: List[int]) -> str:
                if code_str.startswith("F"):
                    return "bass"
                if code_str == "C3":
                    return "alto"
                if code_str == "C4":
                    return "tenor"
                if code_str.startswith("G"):
                    return "treble"
                low_p = part_nm.lower()
                if "viola" in low_p or "中提琴" in part_nm:
                    return "alto"
                if any(k in low_p for k in ("cello", "contrabass", "double bass", "bassoon", "timpani")) or any(k in part_nm for k in ("大提琴", "低音")):
                    return "bass"
                return "bass" if (fallback_mids and float(np.mean(fallback_mids)) < 57.0) else "treble"

            p_mids = [m for ms in all_staff_lists[p_i] for ev in ms for m in ev.midi_notes]
            if n_st == 1:
                p_name, h_tag = raw_nm, ""
                clef_s = _map_ms_clef(decl_c, raw_nm, p_mids)
                imb = _guess_instrument_timbre(raw_nm)
            elif is_piano_two:
                p_name = "右手 RH" if p_i == 0 else "左手 LH"
                h_tag = "RH" if p_i == 0 else "LH"
                clef_s = "treble" if p_i == 0 else "bass"
                imb = "鋼琴"
                bg_i = 0
            else:
                p_name = raw_nm or f"樂器 {p_i + 1}"
                h_tag = f"P{p_i + 1}"
                clef_s = _map_ms_clef(decl_c, p_name, p_mids)
                imb = _guess_instrument_timbre(p_name)
            sym.parts.append(_SymPart(name=p_name, clef=clef_s, hand=h_tag, timbre=imb, brace_group=bg_i))

        n_m = max((len(lst) for lst in all_staff_lists), default=0)
        for i in range(n_m):
            pe = [all_staff_lists[p_i][i] if i < len(all_staff_lists[p_i]) else [] for p_i in range(n_st)]
            m_dur_i = m_durations[i] if i < len(m_durations) else sym.beats_per_measure
            m_ts_i = m_time_sigs[i] if i < len(m_time_sigs) else sym.time_sig
            sym.measures.append(
                _SymMeasure(
                    measure_number=i + 1,
                    duration_beats=m_dur_i,
                    rh_events=pe[0] if n_st >= 1 else [],
                    lh_events=pe[1] if n_st >= 2 else [],
                    part_events=pe,
                    repeat_start=(m_rep_starts[i] if i < len(m_rep_starts) else False),
                    repeat_end=(m_rep_ends[i] if i < len(m_rep_ends) else False),
                    time_sig=m_ts_i,
                )
            )
        return sym

    # ------------------------------------------------------------------
    # 4. 高解析 A4 向量五線譜繪製 + 精準座標 ScoreAnalysis 建構
    # ------------------------------------------------------------------
    @classmethod
    def _render_and_build_analysis(
        cls,
        sym: _SymScore,
        source_format: str,
        page_width: Optional[int] = None,
        measures_per_line: Optional[int] = None,
    ) -> Tuple[List[np.ndarray], ScoreAnalysis]:
        W = max(900, min(4800, int(page_width))) if page_width else cls.PAGE_W
        H = cls.PAGE_H
        # 若未建立 sym.parts（例如 MIDI 單/雙軌），自動補齊標準 1 行或 2 行鋼琴聲部定義
        if not sym.parts:
            if sym.is_grand_staff:
                sym.parts = [
                    _SymPart(name="右手 RH", clef="treble", hand="RH", timbre="鋼琴", brace_group=0),
                    _SymPart(name="左手 LH", clef="bass", hand="LH", timbre="鋼琴", brace_group=0),
                ]
            else:
                sym.parts = [_SymPart(name="", clef="treble", hand="", timbre="", brace_group=-1)]

        # 若 3 行以上重奏總譜中有雙手大譜表同名聲部（例如兩行都叫 Piano），補上 RH / LH 區分以便狀態列各自獨立顯示喇叭
        if len(sym.parts) >= 3:
            name_counts: Dict[str, int] = {}
            for pt_m in sym.parts:
                if pt_m.name:
                    name_counts[pt_m.name] = name_counts.get(pt_m.name, 0) + 1
            seen_dup: Dict[str, int] = {}
            for pt_m in sym.parts:
                if pt_m.name and name_counts.get(pt_m.name, 0) == 2 and pt_m.brace_group >= 0:
                    idx_d = seen_dup.get(pt_m.name, 0)
                    seen_dup[pt_m.name] = idx_d + 1
                    pt_m.name = f"{pt_m.name} {'RH' if idx_d == 0 else 'LH'}"

        n_parts = len(sym.parts)
        sp = 17.5 if n_parts <= 2 else (15.0 if n_parts <= 4 else 12.8)
        staff_h = 4.0 * sp
        staff_gap = 6.8 * sp if n_parts == 2 else 5.4 * sp
        sys_block_h = n_parts * staff_h + max(0, n_parts - 1) * staff_gap
        margin_l = 152.0 if n_parts >= 3 else 120.0
        margin_r = 72.0

        def get_part_events(sm: _SymMeasure, p_idx: int) -> List[_SymEvent]:
            if sm.part_events and p_idx < len(sm.part_events):
                return sm.part_events[p_idx]
            if p_idx == 0:
                return sm.rh_events
            if p_idx == 1:
                return sm.lh_events
            return []

        if measures_per_line is not None and measures_per_line >= 1:
            # 使用者手動指定每行固定顯示 3~10 小節：自動確保畫布寬度足夠容納而不擠壓音符
            n_fixed = max(1, min(12, int(measures_per_line)))
            min_w_needed = int(round(margin_l + 150.0 + n_fixed * 310.0 + margin_r))
            W = max(W, min(4800, min_w_needed))
            systems: List[List[_SymMeasure]] = [
                sym.measures[i:i + n_fixed]
                for i in range(0, len(sym.measures), n_fixed)
            ]
        else:
            # 依畫布寬度與各小節實際音符密度「動態裝箱」決定每行顯示小節數（寬螢幕自動每行放 5~8 小節，窄視窗 3~4 小節）
            per_note_w = 31.0 if sp >= 17.0 else (27.5 if sp >= 14.5 else 24.0)
            systems = []
            cur_sys: List[_SymMeasure] = []
            cur_w = 0.0
            for sm in sym.measures:
                n_ev = max([len(get_part_events(sm, pi)) for pi in range(n_parts)] + [1])
                req_w = max(190.0, 72.0 + n_ev * per_note_w)
                if sm.repeat_start:
                    req_w += 18.0
                if sm.repeat_end:
                    req_w += 18.0
                hdr_est = 160.0 if not systems else 108.0
                sys_cap_w = max(360.0, (W - margin_r) - (margin_l + hdr_est))
                if cur_sys and (len(cur_sys) >= 12 or (cur_w + req_w > sys_cap_w and len(cur_sys) >= 1)):
                    systems.append(cur_sys)
                    cur_sys = [sm]
                    cur_w = req_w
                else:
                    cur_sys.append(sm)
                    cur_w += req_w
            if cur_sys:
                systems.append(cur_sys)

        # 動態計算每個系統頂行最高加線音符所需之上方留白（確保高把位小提琴/長笛 C7/Eb7 絕不被頁頂或上一系統裁切！）
        def _calc_sys_extra_top(sys_ms: List[_SymMeasure]) -> float:
            max_st = 8
            clef0 = sym.parts[0].clef
            for sm in sys_ms:
                for ev in get_part_events(sm, 0):
                    if not ev.is_rest and not ev.is_hidden and ev.midi_notes:
                        st_v, _ = midi_to_staff_step(max(ev.midi_notes), clef0, sym.key_fifths)
                        if st_v > max_st:
                            max_st = st_v
            return max(0.0, (max_st - 8) * (sp * 0.5) + sp * 2.4)

        sys_extra_tops = [_calc_sys_extra_top(sys_ms) for sys_ms in systems]
        sys_gap_base = 155.0 if n_parts <= 2 else 135.0
        max_page_y = H - 85.0

        pages_systems: List[List[Tuple[List[_SymMeasure], float]]] = []
        cur_pg_list: List[Tuple[List[_SymMeasure], float]] = []
        cur_pg_y = 215.0
        for sys_ms, ex_top in zip(systems, sys_extra_tops):
            is_first_pg = (len(pages_systems) == 0)
            if not cur_pg_list:
                base_y = 215.0 if is_first_pg else 115.0
                top_y = max(base_y, ex_top + (200.0 if is_first_pg else 26.0))
                cur_pg_list.append((sys_ms, top_y))
                cur_pg_y = top_y + sys_block_h
            else:
                req_gap = max(sys_gap_base, ex_top + sp * 3.2)
                cand_top_y = cur_pg_y + req_gap
                if cand_top_y + sys_block_h <= max_page_y:
                    cur_pg_list.append((sys_ms, cand_top_y))
                    cur_pg_y = cand_top_y + sys_block_h
                else:
                    pages_systems.append(cur_pg_list)
                    top_y_new = max(115.0, ex_top + 26.0)
                    cur_pg_list = [(sys_ms, top_y_new)]
                    cur_pg_y = top_y_new + sys_block_h
        if cur_pg_list:
            pages_systems.append(cur_pg_list)

        det_inst_lbl = ""
        det_inst_imb = ""
        if n_parts == 1:
            lbl0, imb0 = guess_instrument_from_text(sym.parts[0].name, clef=sym.parts[0].clef)
            if not imb0 or imb0 == "鋼琴":
                lbl_t, imb_t = guess_instrument_from_text(sym.title, clef=sym.parts[0].clef)
                if imb_t and imb_t != "鋼琴":
                    lbl0, imb0 = lbl_t, imb_t
            if imb0 and imb0 != "鋼琴":
                det_inst_lbl = lbl0 or sym.parts[0].name
                det_inst_imb = imb0
                sym.parts[0].timbre = imb0
                if not sym.parts[0].name or sym.parts[0].name.lower() == "piano":
                    sym.parts[0].name = det_inst_lbl

        analysis = ScoreAnalysis(
            beats_per_measure=sym.beats_per_measure,
            enable_repeats=True,
            expression_directives=list(sym.directives),
            detected_time_sig=sym.time_sig,
            detected_bpm=sym.bpm,
            detected_key_fifths=sym.key_fifths,
            detected_instrument_label=det_inst_lbl,
            detected_instrument_timbre=det_inst_imb,
            is_grand_staff=(n_parts >= 2),
            source_format=source_format,
        )
        rgb_pages: List[np.ndarray] = []

        cur_beat = 0.0
        cur_ev_idx = 0
        sys_global_idx = 0
        total_measures_n = len(sym.measures)
        prev_drawn_ts = sym.time_sig

        # 預先整理大括弧群組（例如鋼琴雙手共享一個 { 括弧與置中樂器名，小提琴則獨立顯示）
        brace_spans: List[Tuple[int, int, str]] = []
        pi_g = 0
        while pi_g < n_parts:
            bg = sym.parts[pi_g].brace_group
            if bg >= 0:
                pi_end = pi_g
                while pi_end + 1 < n_parts and sym.parts[pi_end + 1].brace_group == bg:
                    pi_end += 1
                if pi_end > pi_g:
                    grp_lbl = sym.parts[pi_g].name or "Piano"
                    if grp_lbl in ("右手 RH", "左手 LH"):
                        grp_lbl = "Piano"
                    elif grp_lbl.endswith(" RH") or grp_lbl.endswith(" LH"):
                        grp_lbl = grp_lbl[:-3].strip() or "Piano"
                    brace_spans.append((pi_g, pi_end, grp_lbl))
                pi_g = pi_end + 1
            else:
                pi_g += 1
        braced_indices = {i for s0, s1, _ in brace_spans for i in range(s0, s1 + 1)}

        for page_idx, page_sys_list in enumerate(pages_systems):
            qimg = QImage(W, H, QImage.Format.Format_RGB888)
            qimg.fill(QColor(255, 255, 255))
            p = QPainter(qimg)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

            if page_idx == 0:
                title_font = QFont("Serif", 27)
                title_font.setBold(True)
                p.setFont(title_font)
                p.setPen(QColor(18, 20, 26))
                p.drawText(QRectF(80, 48, W - 160, 56), Qt.AlignmentFlag.AlignCenter, sym.title or "Untitled Score")

                if sym.composer:
                    comp_font = QFont("Serif", 14)
                    p.setFont(comp_font)
                    p.setPen(QColor(35, 38, 45))
                    p.drawText(QRectF(80, 110, W - 152, 30), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, sym.composer)

                sub_font = QFont("Serif", 11)
                p.setFont(sub_font)
                p.setPen(QColor(90, 96, 108))
                meta_line = f"{format_key_signature_label(sym.key_fifths)}   •   拍號 {sym.time_sig}   •   ♩ = {sym.bpm}"
                p.drawText(QRectF(80, 114, W - 160, 26), Qt.AlignmentFlag.AlignCenter, meta_line)
                y_start = 215.0
            else:
                y_start = 115.0

            pg_font = QFont("Serif", 11)
            p.setFont(pg_font)
            p.setPen(QColor(110, 115, 125))
            p.drawText(QRectF(0, H - 55, W, 30), Qt.AlignmentFlag.AlignCenter, str(page_idx + 1))

            page_res = PageAnalysis(
                page_index=page_idx,
                width=W,
                height=H,
                skew_angle=0.0,
                detected_time_sig=sym.time_sig,
                detected_bpm=sym.bpm,
                detected_key_fifths=sym.key_fifths,
                is_grand_staff=(n_parts >= 2),
            )

            for local_s_idx, (sys_measures, sys_top_y) in enumerate(page_sys_list):
                part_y_tops = [sys_top_y + pi * (staff_h + staff_gap) for pi in range(n_parts)]
                part_y_bots = [yt + staff_h for yt in part_y_tops]
                sys_bot_y = part_y_bots[-1]

                base_staff_idx = len(page_res.staves)
                sys_staff_indices = [base_staff_idx + pi for pi in range(n_parts)]

                # 繪製各行五線譜橫線與左側樂器名稱
                line_pen = QPen(QColor(35, 38, 45), 1.35)
                part_font = QFont("Serif", 12)
                for pi in range(n_parts):
                    p.setPen(line_pen)
                    for k in range(5):
                        yk = part_y_tops[pi] + k * sp
                        p.drawLine(QPointF(margin_l, yk), QPointF(W - margin_r, yk))
                    if n_parts >= 2 and pi not in braced_indices and sym.parts[pi].name:
                        p.setFont(part_font)
                        p.setPen(QColor(25, 28, 36))
                        p.drawText(
                            QRectF(10.0, part_y_tops[pi], margin_l - 24.0, staff_h),
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                            sym.parts[pi].name[:14],
                        )

                # 左端系統貫穿直線＋僅針對大譜表群組繪製優雅大括弧 { 與置中樂器名
                p.setPen(QPen(QColor(20, 22, 26), 2.1))
                p.drawLine(QPointF(margin_l, part_y_tops[0]), QPointF(margin_l, sys_bot_y))
                for s0, s1, grp_lbl in brace_spans:
                    cls._draw_grand_brace(p, margin_l - 8.0, part_y_tops[s0], part_y_bots[s1])
                    if n_parts >= 3 and grp_lbl:
                        p.setFont(part_font)
                        p.setPen(QColor(25, 28, 36))
                        p.drawText(
                            QRectF(10.0, part_y_tops[s0], margin_l - 34.0, part_y_bots[s1] - part_y_tops[s0]),
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                            grp_lbl[:14],
                        )

                # 繪製每行譜頭（譜號、調號、拍號）
                header_w = 0.0
                for pi in range(n_parts):
                    hw_i = cls._draw_staff_header(
                        p, margin_l, part_y_tops[pi], sp, sym.parts[pi].clef, sym.key_fifths,
                        sym.time_sig if (page_idx == 0 and local_s_idx == 0) else None,
                    )
                    header_w = max(header_w, hw_i)

                # 首頁第一系統上方繪製速度標記（如 Allegro  ♩ = 120）
                if page_idx == 0 and local_s_idx == 0:
                    tempo_str = f"{sym.tempo_text}  " if sym.tempo_text else ""
                    tempo_str += f"♩ = {sym.bpm}"
                    t_font = QFont("Serif", 13)
                    t_font.setBold(True)
                    p.setFont(t_font)
                    p.setPen(QColor(18, 20, 26))
                    p.drawText(QPointF(margin_l + header_w - 28.0, part_y_tops[0] - sp * 1.45), tempo_str)

                content_x0 = margin_l + header_w
                content_w = (W - margin_r) - content_x0
                # 依各小節音符密度等比分配小節寬度（讓密集 16 分音符小節寬敞不擁擠，近似專業 PDF 排版）
                m_weights = [
                    max(1.0, math.sqrt(max([len(get_part_events(sm_i, pi)) for pi in range(n_parts)] + [1]) + 1.5))
                    for sm_i in sys_measures
                ]
                w_sum = sum(m_weights) or 1.0
                m_widths = [content_w * (w_i / w_sum) for w_i in m_weights]

                sys_staves: List[StaffInfo] = []
                for pi in range(n_parts):
                    st_i = base_staff_idx + pi
                    pair_idx = (base_staff_idx + 1 if pi == 0 else base_staff_idx) if n_parts == 2 else None
                    sys_staves.append(
                        StaffInfo(
                            page_index=page_idx,
                            staff_index=st_i,
                            y_top_norm=part_y_tops[pi] / H,
                            y_bot_norm=part_y_bots[pi] / H,
                            x_left_norm=margin_l / W,
                            x_right_norm=(W - margin_r) / W,
                            spacing_norm=sp / H,
                            clef=sym.parts[pi].clef,
                            key_fifths=sym.key_fifths,
                            system_index=sys_global_idx,
                            paired_staff_index=pair_idx,
                            system_staff_indices=list(sys_staff_indices),
                            part_name=sym.parts[pi].name,
                            instrument_timbre=sym.parts[pi].timbre,
                        )
                    )

                mx_cursor = content_x0
                for m_pos, sm in enumerate(sys_measures):
                    m_w = m_widths[m_pos]
                    mx1 = mx_cursor
                    mx2 = mx1 + m_w
                    mx_cursor = mx2
                    is_final_m = (sm.measure_number == total_measures_n)

                    # 小節號（每系統行首繪製，簡潔專業）
                    if m_pos == 0 and sm.measure_number > 1:
                        mn_font = QFont("Serif", 9)
                        mn_font.setItalic(True)
                        p.setFont(mn_font)
                        p.setPen(QColor(75, 82, 95))
                        p.drawText(QPointF(mx1 - 8.0, part_y_tops[0] - 10.0), str(sm.measure_number))

                    # 曲中拍號變更繪製
                    ts_shift = 0.0
                    cur_m_ts = sm.time_sig or sym.time_sig
                    if cur_m_ts != prev_drawn_ts and "/" in cur_m_ts:
                        num_s, den_s = cur_m_ts.split("/", 1)
                        ts_f = QFont("Serif", 16)
                        ts_f.setBold(True)
                        p.setFont(ts_f)
                        p.setPen(QColor(20, 22, 26))
                        for py_top in part_y_tops:
                            p.drawText(QRectF(mx1 + 4.0, py_top - 2.0, 24.0, 2.0 * sp + 4.0), Qt.AlignmentFlag.AlignCenter, num_s)
                            p.drawText(QRectF(mx1 + 4.0, py_top + 2.0 * sp - 2.0, 24.0, 2.0 * sp + 4.0), Qt.AlignmentFlag.AlignCenter, den_s)
                        ts_shift = 30.0
                        prev_drawn_ts = cur_m_ts

                    # 小節線（普通／反覆／終止線）
                    if sm.repeat_end:
                        p.setPen(QPen(QColor(20, 22, 26), 4.2))
                        p.drawLine(QPointF(mx2 - 1.5, part_y_tops[0]), QPointF(mx2 - 1.5, sys_bot_y))
                        p.setPen(QPen(QColor(20, 22, 26), 1.5))
                        p.drawLine(QPointF(mx2 - 7.5, part_y_tops[0]), QPointF(mx2 - 7.5, sys_bot_y))
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(QBrush(QColor(20, 22, 26)))
                        for py_top in part_y_tops:
                            p.drawEllipse(QPointF(mx2 - 13.0, py_top + sp * 1.5), 2.5, 2.5)
                            p.drawEllipse(QPointF(mx2 - 13.0, py_top + sp * 2.5), 2.5, 2.5)
                    elif is_final_m:
                        p.setPen(QPen(QColor(20, 22, 26), 4.5))
                        p.drawLine(QPointF(mx2 - 1.5, part_y_tops[0]), QPointF(mx2 - 1.5, sys_bot_y))
                        p.setPen(QPen(QColor(20, 22, 26), 1.5))
                        p.drawLine(QPointF(mx2 - 8.0, part_y_tops[0]), QPointF(mx2 - 8.0, sys_bot_y))
                    else:
                        p.setPen(QPen(QColor(28, 30, 36), 1.6))
                        p.drawLine(QPointF(mx2, part_y_tops[0]), QPointF(mx2, sys_bot_y))

                    if sm.repeat_start:
                        p.setPen(QPen(QColor(20, 22, 26), 4.2))
                        p.drawLine(QPointF(mx1 + 1.5, part_y_tops[0]), QPointF(mx1 + 1.5, sys_bot_y))
                        p.setPen(QPen(QColor(20, 22, 26), 1.5))
                        p.drawLine(QPointF(mx1 + 7.5, part_y_tops[0]), QPointF(mx1 + 7.5, sys_bot_y))
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(QBrush(QColor(20, 22, 26)))
                        for py_top in part_y_tops:
                            p.drawEllipse(QPointF(mx1 + 13.0, py_top + sp * 1.5), 2.5, 2.5)
                            p.drawEllipse(QPointF(mx1 + 13.0, py_top + sp * 2.5), 2.5, 2.5)

                    for st_obj in sys_staves:
                        st_obj.barlines_norm.append(mx2 / W)

                    m_beat_start = cur_beat
                    m_beat_end = cur_beat + sm.duration_beats
                    pad_l = min(28.0, m_w * 0.08) + ts_shift + (12.0 if sm.repeat_start else 0.0)
                    pad_r = min(22.0, m_w * 0.07) + (12.0 if sm.repeat_end else 0.0)
                    usable_mw = max(20.0, m_w - pad_l - pad_r)
                    combined_m: List[NoteEvent] = []
                    lead_m_info = None

                    for pi in range(n_parts):
                        st_obj = sys_staves[pi]
                        part_meta = sym.parts[pi]
                        sy_top, sy_bot = part_y_tops[pi], part_y_bots[pi]
                        m_info = MeasureInfo(
                            page_index=page_idx,
                            staff_index=st_obj.staff_index,
                            measure_number=sm.measure_number,
                            x_start_norm=mx1 / W,
                            x_end_norm=mx2 / W,
                            y_top_norm=sy_top / H,
                            y_bot_norm=sy_bot / H,
                            beat_start=m_beat_start,
                            beat_end=m_beat_end,
                            repeat_start=sm.repeat_start,
                            repeat_end=sm.repeat_end,
                            time_sig=cur_m_ts,
                        )
                        if lead_m_info is None:
                            lead_m_info = m_info
                        ev_list = get_part_events(sm, pi)
                        if not ev_list:
                            cx = 0.5 * (mx1 + pad_l + mx2 - pad_r)
                            cy = sy_top + sp * 1.25
                            p.setPen(Qt.PenStyle.NoPen)
                            p.setBrush(QBrush(QColor(20, 22, 26)))
                            p.drawRect(QRectF(cx - 8.5, sy_top + sp, 17.0, sp * 0.48))
                            ne = NoteEvent(
                                event_index=0,
                                page_index=page_idx,
                                staff_index=st_obj.staff_index,
                                measure_number=sm.measure_number,
                                note_index_in_measure=1,
                                notes_in_measure=1,
                                x_norm=cx / W,
                                y_norm=cy / H,
                                beat_offset=m_beat_start,
                                duration_beats=sm.duration_beats,
                                is_rest=True,
                                rest_measures=1,
                                note_name="整小節休止",
                                note_type="整小節休止",
                                clef=part_meta.clef,
                                hand=part_meta.hand,
                                system_index=sys_global_idx,
                                part_name=part_meta.name,
                                instrument_timbre=part_meta.timbre,
                            )
                            m_info.notes.append(ne)
                            combined_m.append(ne)
                        else:
                            total_e = len(ev_list)
                            has_hidden_playback = any(e.is_hidden and (not e.is_rest) and e.midi_notes for e in ev_list)
                            # 小節內同音高臨時記號狀態追蹤（同一小節重複升降不重複畫記號，還原時精準畫 ♮）
                            ks_map_m = key_signature_map(sym.key_fifths)
                            active_acc_by_step: Dict[int, int] = {}
                            rendered_items: List[dict] = []

                            for k_i, se in enumerate(ev_list, start=1):
                                frac_b = max(0.0, min(0.95, se.local_beat / max(0.25, sm.duration_beats)))
                                nx = mx1 + pad_l + frac_b * usable_mw
                                n_type, is_hollow, beams, is_dot = _duration_to_meta(se.duration_beats, se.is_rest, se.is_grace)
                                if se.is_rest or not se.midi_notes:
                                    cy = sy_top + 2.0 * sp
                                    if not se.is_hidden:
                                        cls._draw_rest(p, nx, sy_top, sp, se.duration_beats)
                                        rendered_items.append({
                                            "nx": nx, "y_min": cy, "y_max": cy, "avg_y": cy,
                                            "local_beat": se.local_beat, "dur": se.duration_beats,
                                            "beams": 0, "is_grace": False, "is_rest": True,
                                            "se": se, "stem_up": True,
                                        })
                                    ne = NoteEvent(
                                        event_index=0,
                                        page_index=page_idx,
                                        staff_index=st_obj.staff_index,
                                        measure_number=sm.measure_number,
                                        note_index_in_measure=k_i,
                                        notes_in_measure=total_e,
                                        x_norm=nx / W,
                                        y_norm=cy / H,
                                        beat_offset=m_beat_start + se.local_beat,
                                        duration_beats=se.duration_beats,
                                        is_rest=True,
                                        note_name="休止",
                                        note_type=n_type,
                                        articulation=se.articulation,
                                        clef=part_meta.clef,
                                        hand=part_meta.hand,
                                        system_index=sys_global_idx,
                                        part_name=part_meta.name,
                                        instrument_timbre=part_meta.timbre,
                                    )
                                    m_info.notes.append(ne)
                                    combined_m.append(ne)
                                    continue

                                ys_px: List[float] = []
                                names: List[str] = []
                                is_whole_note = (se.duration_beats >= 3.5 and not se.is_grace)
                                for mv in se.midi_notes:
                                    step, raw_disp = midi_to_staff_step(mv, part_meta.clef, sym.key_fifths)
                                    # 計算此音實際升降狀態 (-1, 0, +1) 並與小節內現行狀態比對
                                    letter_idx = (step + 2) % 7 if part_meta.clef == "treble" else (
                                        (step + 4) % 7 if part_meta.clef == "bass" else (
                                            (step + 3) % 7 if part_meta.clef == "alto" else (step + 1) % 7
                                        )
                                    )
                                    ks_acc = ks_map_m[letter_idx]
                                    cur_actual = ks_acc if raw_disp == 0 else (0 if raw_disp == 2 else raw_disp)
                                    prev_actual = active_acc_by_step.get(step, ks_acc)
                                    if cur_actual == prev_actual:
                                        disp_acc = 0
                                    else:
                                        disp_acc = 2 if cur_actual == 0 else cur_actual
                                        active_acc_by_step[step] = cur_actual

                                    ny = sy_bot - step * (sp * 0.5)
                                    ys_px.append(ny)
                                    names.append(midi_to_note_name(mv, sym.key_fifths))
                                    if not se.is_hidden:
                                        cls._draw_notehead_and_ledgers(
                                            p, nx, ny, sy_top, sy_bot, sp,
                                            is_hollow=(is_hollow or se.force_hollow), is_grace=se.is_grace,
                                            disp_acc=disp_acc, is_dotted=(is_dot or se.is_dotted),
                                            is_whole=is_whole_note,
                                        )

                                avg_y = float(np.mean(ys_px))
                                def_stem_up = avg_y >= (sy_top + 2.0 * sp)
                                if not se.is_hidden:
                                    rendered_items.append({
                                        "nx": nx,
                                        "y_min": min(ys_px),
                                        "y_max": max(ys_px),
                                        "avg_y": avg_y,
                                        "local_beat": se.local_beat,
                                        "dur": se.duration_beats,
                                        "beams": beams,
                                        "is_grace": se.is_grace,
                                        "is_rest": False,
                                        "se": se,
                                        "stem_up": def_stem_up,
                                        "has_stem": (se.duration_beats < 3.5),
                                    })

                                # 若本小節同時存在隱藏實奏聲部（例如 32 分音符震音實奏），則外顯空心記譜震音符頭僅供繪製、不重複觸發發聲，避免與實奏聲部撞音卡拍
                                if (not se.is_hidden) and se.force_hollow and se.duration_beats <= 0.25 and has_hidden_playback:
                                    continue

                                rep_midi = se.midi_notes[-1]
                                rep_y = ys_px[-1]
                                disp_name = "+".join(names) if len(names) <= 3 else f"{names[0]}..{names[-1]}({len(names)}音)"
                                if se.is_grace:
                                    disp_name = f"({disp_name})"

                                v_scale = 1.0
                                v_mark = ""
                                if se.midi_velocity is not None and not sym.directives:
                                    v_scale = round(max(0.28, min(1.38, float(se.midi_velocity) / 90.0)), 3)
                                    mv_v = se.midi_velocity
                                    v_mark = (
                                        "pp" if mv_v < 42 else (
                                            "p" if mv_v < 60 else (
                                                "mp" if mv_v < 76 else (
                                                    "mf" if mv_v < 94 else ("f" if mv_v < 112 else "ff")
                                                )
                                            )
                                        )
                                    )

                                ne = NoteEvent(
                                    event_index=0,
                                    page_index=page_idx,
                                    staff_index=st_obj.staff_index,
                                    measure_number=sm.measure_number,
                                    note_index_in_measure=k_i,
                                    notes_in_measure=total_e,
                                    x_norm=nx / W,
                                    y_norm=rep_y / H,
                                    beat_offset=m_beat_start + se.local_beat,
                                    duration_beats=se.duration_beats,
                                    is_rest=False,
                                    is_grace=se.is_grace,
                                    is_hollow=is_hollow,
                                    is_dotted=(is_dot or se.is_dotted),
                                    beam_count=beams,
                                    midi_note=rep_midi,
                                    note_name=disp_name,
                                    note_type=n_type,
                                    articulation=se.articulation,
                                    midi_notes=list(se.midi_notes),
                                    note_ys_norm=[y_v / H for y_v in ys_px],
                                    clef=part_meta.clef,
                                    hand=part_meta.hand,
                                    system_index=sys_global_idx,
                                    part_name=part_meta.name,
                                    instrument_timbre=part_meta.timbre,
                                    velocity_scale=v_scale,
                                    dynamic_mark=v_mark,
                                    tremolo_alt_notes=list(se.tremolo_alt_notes),
                                )
                                m_info.notes.append(ne)
                                combined_m.append(ne)

                            # === 專業排版符槓連音（Beaming）與孤立音符符幹／弧形符尾 ===
                            beam_groups = cls._split_beam_groups(rendered_items, cur_m_ts)
                            beamed_ids = {id(it) for grp in beam_groups for it in grp}
                            for grp in beam_groups:
                                grp_stem_up = cls._draw_beam_group(p, grp, sy_top, sp)
                                for it in grp:
                                    it["stem_up"] = grp_stem_up
                            for it in rendered_items:
                                if it["is_rest"] or id(it) in beamed_ids:
                                    continue
                                if it.get("has_stem", False):
                                    cls._draw_stem_and_flag(
                                        p, it["nx"], it["y_min"], it["y_max"], sp,
                                        stem_up=it["stem_up"], beams=it["beams"], is_grace=it["is_grace"],
                                    )

                            # === 繪製演奏記號（跳音、重音、保持音、顫音、延長記號） ===
                            for it in rendered_items:
                                if it["is_rest"]:
                                    continue
                                art_s = it["se"].articulation or ""
                                if art_s:
                                    cls._draw_articulation_marks(
                                        p, it["nx"], it["y_min"], it["y_max"],
                                        sy_top, sy_bot, sp, it["stem_up"], art_s,
                                    )

                            # === 繪製小節內圓滑線（Slur） ===
                            slur_open_it = None
                            for it in rendered_items:
                                if it["is_rest"]:
                                    continue
                                se_cur = it["se"]
                                if se_cur.slur_end and slur_open_it is not None:
                                    curve_up = not slur_open_it["stem_up"]
                                    y_s = (slur_open_it["y_min"] - sp * 0.75) if curve_up else (slur_open_it["y_max"] + sp * 0.75)
                                    y_e = (it["y_min"] - sp * 0.75) if curve_up else (it["y_max"] + sp * 0.75)
                                    cls._draw_slur(p, slur_open_it["nx"], y_s, it["nx"], y_e, sp, curve_up=curve_up)
                                    slur_open_it = None
                                if se_cur.slur_start:
                                    slur_open_it = it
                            if slur_open_it is not None:
                                last_note_its = [x for x in rendered_items if not x["is_rest"]]
                                if last_note_its and last_note_its[-1] is not slur_open_it:
                                    it_e = last_note_its[-1]
                                    curve_up = not slur_open_it["stem_up"]
                                    y_s = (slur_open_it["y_min"] - sp * 0.75) if curve_up else (slur_open_it["y_max"] + sp * 0.75)
                                    y_e = (it_e["y_min"] - sp * 0.75) if curve_up else (it_e["y_max"] + sp * 0.75)
                                    cls._draw_slur(p, slur_open_it["nx"], y_s, it_e["nx"], y_e, sp, curve_up=curve_up)

                        st_obj.measures.append(m_info)

                    # 將本小節內的強弱表情與漸強漸弱符號繪製於譜面上
                    if sym.directives:
                        dyn_font = QFont("Serif", 12)
                        dyn_font.setBold(True)
                        dyn_font.setItalic(True)
                        for d_item in sym.directives:
                            if d_item.kind == "fermata" or getattr(d_item, "is_hidden", False):
                                continue
                            if m_beat_start - 0.04 <= d_item.beat_start < m_beat_end - 0.04:
                                d_pi = d_item.staff_index if 0 <= d_item.staff_index < n_parts else 0
                                d_frac = max(0.0, min(0.92, (d_item.beat_start - m_beat_start) / max(0.25, sm.duration_beats)))
                                dx0 = mx1 + pad_l + d_frac * usable_mw
                                dy_base = part_y_bots[d_pi] + sp * 1.65
                                # 若該處有低加線音符（如 Piano RH 的 A3），自動將強弱記號再往下避開不重疊
                                near_ys = [
                                    ev_n.y_norm * H for ev_n in combined_m
                                    if (not ev_n.is_rest)
                                    and ev_n.staff_index == sys_staves[d_pi].staff_index
                                    and abs(ev_n.x_norm * W - dx0) <= sp * 2.0
                                ]
                                if near_ys:
                                    dy_base = max(dy_base, max(near_ys) + sp * 1.35)
                                if d_pi + 1 < n_parts:
                                    dy_base = min(dy_base, part_y_tops[d_pi + 1] - sp * 0.85)
                                if d_item.kind in ("cresc", "dim") and d_item.label in ("<", ">"):
                                    end_in_m = min(m_beat_end, max(d_item.beat_start + 0.35, d_item.beat_end))
                                    e_frac = max(d_frac + 0.08, min(0.98, (end_in_m - m_beat_start) / max(0.25, sm.duration_beats)))
                                    dx1 = mx1 + pad_l + e_frac * usable_mw
                                    p.setPen(QPen(QColor(25, 28, 36), 1.6))
                                    if d_item.kind == "cresc":
                                        p.drawLine(QPointF(dx0, dy_base - 4.0), QPointF(dx1, dy_base - 9.0))
                                        p.drawLine(QPointF(dx0, dy_base - 4.0), QPointF(dx1, dy_base + 1.0))
                                    else:
                                        p.drawLine(QPointF(dx0, dy_base - 9.0), QPointF(dx1, dy_base - 4.0))
                                        p.drawLine(QPointF(dx0, dy_base + 1.0), QPointF(dx1, dy_base - 4.0))
                                elif d_item.kind == "trill":
                                    p.setFont(dyn_font)
                                    p.setPen(QColor(20, 22, 26))
                                    p.drawText(QPointF(dx0 - 6.0, part_y_tops[d_pi] - sp * 0.85), "tr")
                                elif d_item.kind == "tech":
                                    # 奏法標記（pizz. / arco）繪製於對應聲部五線譜上方
                                    tech_font = QFont("Serif", 11)
                                    tech_font.setItalic(True)
                                    tech_font.setBold(True)
                                    p.setFont(tech_font)
                                    p.setPen(QColor(25, 28, 36))
                                    p.drawText(QPointF(dx0 - 4.0, part_y_tops[d_pi] - sp * 1.05), d_item.label)
                                elif d_item.kind == "tempo_abs":
                                    # 曲中速度變化標記（如 Lento. / Allegro molto vivace.）繪製於頂行五線譜上方
                                    t_font = QFont("Serif", 11)
                                    t_font.setBold(True)
                                    p.setFont(t_font)
                                    p.setPen(QColor(20, 22, 26))
                                    p.drawText(QPointF(dx0 - 4.0, part_y_tops[0] - sp * 1.15), d_item.label)
                                elif d_item.kind == "pedal":
                                    # 繪製標準鋼琴延音踏板記號 Ped. ────────┘
                                    ped_y = part_y_bots[d_pi] + sp * 2.35
                                    p.setFont(dyn_font)
                                    p.setPen(QColor(20, 22, 26))
                                    p.drawText(QPointF(dx0 - 4.0, ped_y), "Ped.")
                                    end_in_m = min(m_beat_end, max(d_item.beat_start + 0.5, d_item.beat_end))
                                    e_frac = max(d_frac + 0.10, min(0.98, (end_in_m - m_beat_start) / max(0.25, sm.duration_beats)))
                                    dx1 = mx1 + pad_l + e_frac * usable_mw
                                    line_x0 = dx0 + sp * 2.5
                                    if dx1 > line_x0 + 6.0:
                                        p.setPen(QPen(QColor(25, 28, 36), 1.3))
                                        p.drawLine(QPointF(line_x0, ped_y - 2.0), QPointF(dx1, ped_y - 2.0))
                                        if d_item.beat_end <= m_beat_end + 0.05:
                                            p.drawLine(QPointF(dx1, ped_y - 2.0), QPointF(dx1, ped_y - sp * 0.7))
                                else:
                                    p.setFont(dyn_font)
                                    p.setPen(QColor(20, 22, 26))
                                    p.drawText(QPointF(dx0 - 4.0, dy_base), d_item.label)

                    combined_m.sort(
                        key=lambda e: (round(e.beat_offset, 4), e.staff_index, e.is_rest),
                    )
                    for ne in combined_m:
                        cur_ev_idx += 1
                        ne.event_index = cur_ev_idx
                        page_res.events.append(ne)
                        analysis.events.append(ne)

                    if lead_m_info is not None:
                        analysis.playback_measures.append(
                            PlaybackMeasure(
                                measure=lead_m_info,
                                beat_start=m_beat_start,
                                beat_end=m_beat_end,
                                repeat_pass=1,
                            )
                        )
                    cur_beat = m_beat_end

                page_res.staves.extend(sys_staves)
                sys_global_idx += 1

            p.end()

            ptr = qimg.constBits()
            ptr.setsize(H * qimg.bytesPerLine())
            arr = np.frombuffer(ptr, dtype=np.uint8).reshape(H, qimg.bytesPerLine())[:, :W * 3].reshape(H, W, 3).copy()
            rgb_pages.append(arr)
            analysis.pages.append(page_res)

        analysis.total_beats = cur_beat
        analysis.total_measures = len(sym.measures)
        if sym.directives or any(e.articulation for e in analysis.events):
            apply_expression_directives(
                analysis.events,
                sym.directives,
                beats_per_measure=sym.beats_per_measure,
                base_bpm=float(sym.bpm),
            )
        if any(sm.repeat_start or sm.repeat_end for sm in sym.measures):
            from src.core.score_analyzer import ScoreAnalyzer
            ScoreAnalyzer().rebuild_timeline(
                analysis,
                beats_per_measure=sym.beats_per_measure,
                enable_repeats=True,
            )
        return rgb_pages, analysis

    # ------------------------------------------------------------------
    # 向量音樂符號繪製與專業符槓連音（Beaming）輔助函式
    # ------------------------------------------------------------------
    @staticmethod
    def _split_beam_groups(rendered_items: List[dict], time_sig: str) -> List[List[dict]]:
        """依拍號節奏分組規則，將連續可連音之 8/16/32 分音符群組化（近似專業 PDF 排版）。"""
        num, den = 4, 4
        if time_sig and "/" in time_sig:
            try:
                ns, ds = time_sig.split("/", 1)
                num, den = int(ns), int(ds)
            except ValueError:
                pass
        # 複拍子（6/8, 9/8, 12/8）每 1.5 拍（3 個八分音符）一組；二拍子（2/2）每 2 拍一組；其餘每 1 拍一組
        if den == 8 and num in (6, 9, 12):
            group_size = 1.5
        elif den == 2:
            group_size = 2.0
        else:
            group_size = 1.0

        raw_groups: List[Tuple[int, List[dict]]] = []
        cur_grp: List[dict] = []
        cur_slot = -1
        prev_end_b = -1.0

        for it in rendered_items:
            if it["is_rest"] or it["is_grace"] or it["beams"] <= 0:
                if cur_grp:
                    raw_groups.append((cur_slot, cur_grp))
                    cur_grp = []
                    cur_slot = -1
                continue
            slot = int(math.floor((it["local_beat"] + 1e-4) / group_size))
            if cur_grp and (slot != cur_slot or it["local_beat"] > prev_end_b + 0.08):
                raw_groups.append((cur_slot, cur_grp))
                cur_grp = []
            cur_grp.append(it)
            cur_slot = slot
            prev_end_b = it["local_beat"] + it["dur"]

        if cur_grp:
            raw_groups.append((cur_slot, cur_grp))

        # 4/4 拍經典排版規則：若同一半小節（第 1+2 拍或第 3+4 拍）相鄰兩組皆為純八分音符且無休止間隙，合併為 4 連音符槓！
        if num == 4 and den == 4 and group_size == 1.0 and len(raw_groups) >= 2:
            merged_groups: List[List[dict]] = []
            i = 0
            while i < len(raw_groups):
                s1, g1 = raw_groups[i]
                if i + 1 < len(raw_groups):
                    s2, g2 = raw_groups[i + 1]
                    same_half = (s1 == 0 and s2 == 1) or (s1 == 2 and s2 == 3)
                    all_eighth = all(x["beams"] == 1 for x in g1) and all(x["beams"] == 1 for x in g2)
                    contiguous = g2[0]["local_beat"] <= (g1[-1]["local_beat"] + g1[-1]["dur"] + 0.08)
                    if same_half and all_eighth and contiguous and (len(g1) + len(g2) <= 4):
                        merged_groups.append(g1 + g2)
                        i += 2
                        continue
                merged_groups.append(g1)
                i += 1
        else:
            merged_groups = [g for _, g in raw_groups]

        return [g for g in merged_groups if len(g) >= 2]

    @staticmethod
    def _draw_beam_group(p: QPainter, group: List[dict], sy_top: float, sp: float) -> bool:
        """繪製一組連音符的統一符幹、斜率符槓（8/16/32 分多層符槓）與附點半截短槓（beamlet）。"""
        mid_y = sy_top + 2.0 * sp
        max_above = max(mid_y - it["y_min"] for it in group)
        max_below = max(it["y_max"] - mid_y for it in group)
        stem_up = max_below >= max_above

        rx = sp * 0.54
        sx_list = [(it["nx"] + rx - 0.8) if stem_up else (it["nx"] - rx + 0.8) for it in group]
        sx0, sx1 = sx_list[0], sx_list[-1]
        dx_tot = max(1.0, sx1 - sx0)

        max_beams = max(it["beams"] for it in group)
        base_len = sp * (3.05 + 0.42 * max(0, max_beams - 1))
        min_stem = sp * (2.35 + 0.42 * max(0, max_beams - 1))

        y0_raw = (group[0]["y_min"] - base_len) if stem_up else (group[0]["y_max"] + base_len)
        y1_raw = (group[-1]["y_min"] - base_len) if stem_up else (group[-1]["y_max"] + base_len)
        max_dy = min(sp * 1.25, dx_tot * 0.22)
        dy = max(-max_dy, min(max_dy, y1_raw - y0_raw))
        y_mid = 0.5 * (y0_raw + y1_raw)
        y0 = y_mid - 0.5 * dy
        y1 = y_mid + 0.5 * dy

        # 確保群組內每一顆音符的符幹長度皆不低於 min_stem（絕不撞到符頭）
        if stem_up:
            shift = 0.0
            for idx_i, it in enumerate(group):
                yb_i = y0 + (y1 - y0) * ((sx_list[idx_i] - sx0) / dx_tot)
                need_y = it["y_min"] - min_stem
                if yb_i > need_y:
                    shift = max(shift, yb_i - need_y)
            y0 -= shift
            y1 -= shift
        else:
            shift = 0.0
            for idx_i, it in enumerate(group):
                yb_i = y0 + (y1 - y0) * ((sx_list[idx_i] - sx0) / dx_tot)
                need_y = it["y_max"] + min_stem
                if yb_i < need_y:
                    shift = max(shift, need_y - yb_i)
            y0 += shift
            y1 += shift

        def y_beam_at(x_val: float) -> float:
            return y0 + (y1 - y0) * ((x_val - sx0) / dx_tot)

        # 1. 繪製全部符幹
        p.setPen(QPen(QColor(18, 20, 24), 1.85))
        for idx_i, it in enumerate(group):
            sxi = sx_list[idx_i]
            y_start = it["y_max"] if stem_up else it["y_min"]
            p.drawLine(QPointF(sxi, y_start), QPointF(sxi, y_beam_at(sxi)))

        # 2. 繪製多層實心斜體符槓（含 16 分／32 分次級符槓與附點短槓 beamlet）
        beam_thick = sp * 0.34
        beam_step = sp * 0.52
        dir_in = 1.0 if stem_up else -1.0

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(18, 20, 24)))

        def draw_bar(xa: float, xb: float, level: int):
            off = (level - 1) * beam_step * dir_in
            ya = y_beam_at(xa) + off
            yb = y_beam_at(xb) + off
            poly = QPolygonF([
                QPointF(xa - 0.5, ya),
                QPointF(xb + 0.5, yb),
                QPointF(xb + 0.5, yb + beam_thick * dir_in),
                QPointF(xa - 0.5, ya + beam_thick * dir_in),
            ])
            p.drawPolygon(poly)

        # 第 1 層主符槓（八分音符）貫穿整組
        draw_bar(sx0, sx1, 1)

        # 第 2 層（十六分）與第 3 層（三十二分）次級符槓
        n_g = len(group)
        for lvl in range(2, max_beams + 1):
            idx_r = 0
            while idx_r < n_g:
                if group[idx_r]["beams"] < lvl:
                    idx_r += 1
                    continue
                r_end = idx_r
                while r_end + 1 < n_g and group[r_end + 1]["beams"] >= lvl:
                    r_end += 1
                if r_end > idx_r:
                    draw_bar(sx_list[idx_r], sx_list[r_end], lvl)
                else:
                    # 單顆 16/32 分音符（如附點八分＋十六分）繪製向內短槓 beamlet
                    if idx_r == 0:
                        nb_dx = sx_list[1] - sx_list[0]
                        hook_len = min(sp * 0.82, max(5.0, nb_dx * 0.42))
                        draw_bar(sx_list[0], sx_list[0] + hook_len, lvl)
                    elif idx_r == n_g - 1:
                        nb_dx = sx_list[idx_r] - sx_list[idx_r - 1]
                        hook_len = min(sp * 0.82, max(5.0, nb_dx * 0.42))
                        draw_bar(sx_list[idx_r] - hook_len, sx_list[idx_r], lvl)
                    else:
                        d_left = sx_list[idx_r] - sx_list[idx_r - 1]
                        d_right = sx_list[idx_r + 1] - sx_list[idx_r]
                        if d_left <= d_right:
                            hook_len = min(sp * 0.82, max(5.0, d_left * 0.42))
                            draw_bar(sx_list[idx_r] - hook_len, sx_list[idx_r], lvl)
                        else:
                            hook_len = min(sp * 0.82, max(5.0, d_right * 0.42))
                            draw_bar(sx_list[idx_r], sx_list[idx_r] + hook_len, lvl)
                idx_r = r_end + 1

        return stem_up

    @staticmethod
    def _draw_slur(p: QPainter, x1: float, y1: float, x2: float, y2: float, sp: float, curve_up: bool = True):
        """繪製兩端尖細、中段飽滿的專業樂譜圓滑線（Slur）。"""
        dx = x2 - x1
        if dx < 6.0:
            return
        sgn = -1.0 if curve_up else 1.0
        arch = min(sp * 2.1, max(sp * 0.75, dx * 0.14))
        thick = 2.6
        cx1 = x1 + dx * 0.28
        cx2 = x1 + dx * 0.72
        cy1 = y1 + (y2 - y1) * 0.28 + sgn * arch
        cy2 = y1 + (y2 - y1) * 0.72 + sgn * arch

        path = QPainterPath()
        path.moveTo(x1, y1)
        path.cubicTo(cx1, cy1 + sgn * thick, cx2, cy2 + sgn * thick, x2, y2)
        path.cubicTo(cx2, cy2, cx1, cy1, x1, y1)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(22, 24, 30)))
        p.drawPath(path)

    @staticmethod
    def _draw_articulation_marks(
        p: QPainter,
        nx: float,
        y_min: float,
        y_max: float,
        sy_top: float,
        sy_bot: float,
        sp: float,
        stem_up: bool,
        articulation: str,
    ):
        """繪製跳音（Staccato）、重音（Accent）、保持音（Tenuto）、顫音（tr）與延長記號（Fermata）。"""
        # 演奏記號慣例放在符頭側（與符幹相反的一側）
        on_below = stem_up
        base_y = (y_max + sp * 0.75) if on_below else (y_min - sp * 0.75)
        step_dir = 1.0 if on_below else -1.0

        if "跳音" in articulation:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(18, 20, 24)))
            p.drawEllipse(QPointF(nx, base_y), 2.3, 2.3)
            base_y += step_dir * sp * 0.55

        if "保持音" in articulation:
            p.setPen(QPen(QColor(18, 20, 24), 2.0))
            p.drawLine(QPointF(nx - sp * 0.45, base_y), QPointF(nx + sp * 0.45, base_y))
            base_y += step_dir * sp * 0.55

        if "重音" in articulation:
            p.setPen(QPen(QColor(18, 20, 24), 1.8))
            p.drawLine(QPointF(nx - sp * 0.48, base_y - 3.0), QPointF(nx + sp * 0.48, base_y))
            p.drawLine(QPointF(nx + sp * 0.48, base_y), QPointF(nx - sp * 0.48, base_y + 3.0))
            base_y += step_dir * sp * 0.65

        if "顫音" in articulation:
            tr_y = min(y_min, sy_top) - sp * 0.9
            tr_font = QFont("Serif", 12)
            tr_font.setBold(True)
            tr_font.setItalic(True)
            p.setFont(tr_font)
            p.setPen(QColor(18, 20, 24))
            p.drawText(QPointF(nx - sp * 0.55, tr_y), "tr")

        if "延長記號" in articulation:
            fy_top = min(y_min, sy_top) - sp * 1.15
            p.setPen(QPen(QColor(18, 20, 24), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(nx - sp * 0.65, fy_top - sp * 0.45, sp * 1.3, sp * 0.9), 0, 180 * 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(18, 20, 24)))
            p.drawEllipse(QPointF(nx, fy_top - sp * 0.08), 2.3, 2.3)

    @staticmethod
    def _draw_accidental_glyph(p: QPainter, cx: float, cy: float, sp: float, acc_type: int, scale: float = 1.0):
        """以向量幾何路徑繪製專業出版級 ♯ (1)、♭ (-1)、♮ (2) 升降還原記號。"""
        s = sp * scale
        col = QColor(18, 20, 24)
        if acc_type == 1:
            # 升記號 ♯：兩條細直線＋兩條傾斜粗橫槓
            p.setPen(QPen(col, max(1.1, s * 0.08)))
            p.drawLine(QPointF(cx - s * 0.16, cy - s * 0.72), QPointF(cx - s * 0.16, cy + s * 0.78))
            p.drawLine(QPointF(cx + s * 0.16, cy - s * 0.78), QPointF(cx + s * 0.16, cy + s * 0.72))
            p.setPen(QPen(col, max(2.2, s * 0.19)))
            p.drawLine(QPointF(cx - s * 0.36, cy - s * 0.14), QPointF(cx + s * 0.36, cy - s * 0.36))
            p.drawLine(QPointF(cx - s * 0.36, cy + s * 0.36), QPointF(cx + s * 0.36, cy + s * 0.14))
        elif acc_type == -1:
            # 降記號 ♭：左側豎筆＋下端流線水滴弧肚
            p.setPen(QPen(col, max(1.3, s * 0.10)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(cx - s * 0.22, cy - s * 0.95), QPointF(cx - s * 0.22, cy + s * 0.48))
            belly = QPainterPath()
            belly.moveTo(cx - s * 0.22, cy - s * 0.05)
            belly.cubicTo(cx + s * 0.34, cy - s * 0.42, cx + s * 0.42, cy + s * 0.18, cx - s * 0.22, cy + s * 0.48)
            p.setPen(QPen(col, max(1.9, s * 0.15)))
            p.drawPath(belly)
        elif acc_type == 2:
            # 還原記號 ♮：交錯兩條豎線＋兩條傾斜粗橫槓
            p.setPen(QPen(col, max(1.1, s * 0.08)))
            p.drawLine(QPointF(cx - s * 0.18, cy - s * 0.78), QPointF(cx - s * 0.18, cy + s * 0.34))
            p.drawLine(QPointF(cx + s * 0.18, cy - s * 0.34), QPointF(cx + s * 0.18, cy + s * 0.78))
            p.setPen(QPen(col, max(2.1, s * 0.18)))
            p.drawLine(QPointF(cx - s * 0.18, cy - s * 0.14), QPointF(cx + s * 0.18, cy - s * 0.32))
            p.drawLine(QPointF(cx - s * 0.18, cy + s * 0.32), QPointF(cx + s * 0.18, cy + s * 0.14))

    @staticmethod
    def _draw_grand_brace(p: QPainter, x: float, y_top: float, y_bot: float):
        """繪製中段飽滿、兩端尖細的鋼琴大譜表花括弧 {。"""
        mid = 0.5 * (y_top + y_bot)
        h = y_bot - y_top
        w_out = min(16.0, max(10.0, h * 0.085))
        path = QPainterPath()
        # 外緣
        path.moveTo(x + 4.0, y_top)
        path.cubicTo(x - w_out * 1.1, y_top + h * 0.14, x + w_out * 0.45, mid - h * 0.12, x - w_out, mid)
        path.cubicTo(x + w_out * 0.45, mid + h * 0.12, x - w_out * 1.1, y_bot - h * 0.14, x + 4.0, y_bot)
        # 內緣（形成出版級粗細漸變）
        path.cubicTo(x - w_out * 0.65, y_bot - h * 0.14, x + w_out * 0.85, mid + h * 0.12, x - w_out + 3.2, mid)
        path.cubicTo(x + w_out * 0.85, mid - h * 0.12, x - w_out * 0.65, y_top + h * 0.14, x + 4.0, y_top)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(20, 22, 26)))
        p.drawPath(path)

    @staticmethod
    def _draw_staff_header(
        p: QPainter,
        x0: float,
        y_top: float,
        sp: float,
        clef: str,
        key_fifths: int,
        time_sig: Optional[str],
    ) -> float:
        x = x0 + 10.0
        col = QColor(18, 20, 24)
        # 譜號（專業出版級貝茲曲線向量繪製，跨平台不依賴外部音樂字型）
        if clef == "treble":
            # 高音譜號 G-clef：流暢 S 形中軸＋上方水滴頂環＋環繞第 2 線 G4 之螺旋＋底部捲點
            cx = x + sp * 1.15
            g_line = y_top + 3.0 * sp
            path = QPainterPath()
            # 底部捲尾向上穿過 G 線與頂環再回到 G 線螺旋
            path.moveTo(cx - sp * 0.25, y_top + sp * 4.85)
            path.cubicTo(cx + sp * 0.45, y_top + sp * 4.95, cx + sp * 0.48, y_top + sp * 4.15, cx + sp * 0.18, y_top + sp * 3.15)
            path.cubicTo(cx - sp * 0.08, y_top + sp * 1.65, cx - sp * 0.35, y_top - sp * 0.45, cx + sp * 0.15, y_top - sp * 1.15)
            path.cubicTo(cx + sp * 0.68, y_top - sp * 0.72, cx + sp * 0.55, y_top + sp * 0.45, cx - sp * 0.15, y_top + sp * 1.45)
            path.cubicTo(cx - sp * 0.92, y_top + sp * 2.38, cx - sp * 0.95, y_top + sp * 3.85, cx + sp * 0.15, y_top + sp * 3.92)
            path.cubicTo(cx + sp * 0.92, y_top + sp * 3.88, cx + sp * 0.95, y_top + sp * 2.42, cx + sp * 0.12, y_top + sp * 2.38)
            path.cubicTo(cx - sp * 0.45, y_top + sp * 2.40, cx - sp * 0.48, y_top + sp * 3.22, cx + sp * 0.08, g_line + sp * 0.32)
            p.setPen(QPen(col, max(2.1, sp * 0.16), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(cx - sp * 0.30, y_top + sp * 4.78), sp * 0.24, sp * 0.24)
            x += sp * 2.35
        elif clef in ("alto", "tenor"):
            # 中音 / 次中音譜號 C-clef（粗細雙直線＋上下對稱大弧指明中央 C 線）
            c_line_y = y_top + (2.0 * sp if clef == "alto" else 1.0 * sp)
            p.setPen(QPen(col, max(3.0, sp * 0.22)))
            p.drawLine(QPointF(x + 2.0, y_top), QPointF(x + 2.0, y_top + 4.0 * sp))
            p.setPen(QPen(col, max(1.5, sp * 0.10)))
            p.drawLine(QPointF(x + sp * 0.45, y_top), QPointF(x + sp * 0.45, y_top + 4.0 * sp))
            p.setPen(QPen(col, max(2.0, sp * 0.15)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(x + sp * 0.48, c_line_y - sp * 1.65, sp * 1.05, sp * 1.60), -90 * 16, 180 * 16)
            p.drawArc(QRectF(x + sp * 0.48, c_line_y + sp * 0.05, sp * 1.05, sp * 1.60), -90 * 16, 180 * 16)
            x += sp * 2.25
        else:
            # 低音譜號 F-clef（飽滿圓點起筆＋優美拋物線滑落＋夾住第 4 線之雙圓點）
            cx = x + sp * 0.65
            f_line = y_top + sp * 1.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(cx, f_line), sp * 0.32, sp * 0.32)
            path = QPainterPath()
            path.moveTo(cx - sp * 0.15, f_line)
            path.cubicTo(cx - sp * 0.15, y_top - sp * 0.15, cx + sp * 1.15, y_top - sp * 0.15, cx + sp * 1.18, y_top + sp * 1.15)
            path.cubicTo(cx + sp * 1.18, y_top + sp * 2.45, cx + sp * 0.35, y_top + sp * 3.15, cx - sp * 0.32, y_top + sp * 3.45)
            p.setPen(QPen(col, max(2.4, sp * 0.18), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(cx + sp * 1.55, y_top + sp * 0.52), sp * 0.17, sp * 0.17)
            p.drawEllipse(QPointF(cx + sp * 1.55, y_top + sp * 1.48), sp * 0.17, sp * 0.17)
            x += sp * 2.45

        # 調號升降記號（使用向量 ♯ / ♭ 路徑）
        f = max(-7, min(7, int(key_fifths)))
        if f != 0:
            sharp_steps_treble = (8, 5, 9, 6, 3, 7, 4)
            sharp_steps_bass = (6, 3, 7, 4, 1, 5, 2)
            sharp_steps_alto = (7, 4, 8, 5, 2, 6, 3)
            flat_steps_treble = (4, 7, 3, 6, 2, 5, 1)
            flat_steps_bass = (2, 5, 1, 4, 0, 3, -1)
            flat_steps_alto = (3, 6, 2, 5, 1, 4, 0)
            if f > 0:
                steps = sharp_steps_alto if clef in ("alto", "tenor") else (sharp_steps_treble if clef == "treble" else sharp_steps_bass)
            else:
                steps = flat_steps_alto if clef in ("alto", "tenor") else (flat_steps_treble if clef == "treble" else flat_steps_bass)
            acc_kind = 1 if f > 0 else -1
            x += 4.0
            for i in range(abs(f)):
                ay = (y_top + 4.0 * sp) - steps[i] * (sp * 0.5)
                SymbolicScoreLoader._draw_accidental_glyph(p, x + 4.0, ay, sp, acc_kind, scale=0.95)
                x += sp * 0.72
            x += 6.0

        # 拍號（僅首行）
        if time_sig and "/" in time_sig:
            num, den = time_sig.split("/", 1)
            ts_font = QFont("Serif", max(14, int(round(sp * 1.05))))
            ts_font.setBold(True)
            p.setFont(ts_font)
            p.setPen(col)
            p.drawText(QRectF(x, y_top - 2.0, 26.0, 2.0 * sp + 4.0), Qt.AlignmentFlag.AlignCenter, num)
            p.drawText(QRectF(x, y_top + 2.0 * sp - 2.0, 26.0, 2.0 * sp + 4.0), Qt.AlignmentFlag.AlignCenter, den)
            x += 34.0

        return (x - x0) + 10.0

    @staticmethod
    def _draw_notehead_and_ledgers(
        p: QPainter,
        nx: float,
        ny: float,
        sy_top: float,
        sy_bot: float,
        sp: float,
        is_hollow: bool,
        is_grace: bool,
        disp_acc: int,
        is_dotted: bool,
        is_whole: bool = False,
    ):
        # 上下加線
        p.setPen(QPen(QColor(30, 34, 42), 1.45))
        ledge_hw = sp * (0.88 if is_whole else 0.76)
        if ny < sy_top - sp * 0.45:
            ly = sy_top - sp
            while ly >= ny - sp * 0.25:
                p.drawLine(QPointF(nx - ledge_hw, ly), QPointF(nx + ledge_hw, ly))
                ly -= sp
        elif ny > sy_bot + sp * 0.45:
            ly = sy_bot + sp
            while ly <= ny + sp * 0.25:
                p.drawLine(QPointF(nx - ledge_hw, ly), QPointF(nx + ledge_hw, ly))
                ly += sp

        # 臨時記號（向量 ♯ / ♭ / ♮）
        if disp_acc != 0:
            SymbolicScoreLoader._draw_accidental_glyph(p, nx - sp * 1.12, ny, sp, disp_acc, scale=0.88)

        # 出版級橢圓符頭
        col = QColor(18, 20, 24)
        rx = sp * (0.40 if is_grace else (0.72 if is_whole else 0.58))
        ry = sp * (0.30 if is_grace else (0.46 if is_whole else 0.42))
        p.save()
        p.translate(nx, ny)
        if is_whole:
            # 全音符：外寬橢圓＋內斜空白橢圓（左右壁厚、上下壁薄，完全比照出版字型）
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(0.0, 0.0), rx, ry)
            p.rotate(22.0)
            p.setBrush(QBrush(QColor(255, 255, 255)))
            p.drawEllipse(QPointF(0.0, 0.0), rx * 0.54, ry * 0.70)
        elif is_hollow:
            # 二分音符：傾斜實心外橢圓＋內切細長白心（呈現上下厚、左右細的優雅字體感）
            p.rotate(-22.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(0.0, 0.0), rx, ry)
            p.setBrush(QBrush(QColor(255, 255, 255)))
            p.drawEllipse(QPointF(0.0, 0.0), rx * 0.72, ry * 0.44)
        else:
            p.rotate(-20.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(0.0, 0.0), rx, ry)
        p.restore()

        # 附點
        if is_dotted:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(nx + rx + 4.8, ny - 1.5), 2.4, 2.4)

    @staticmethod
    def _draw_stem_and_flag(
        p: QPainter,
        nx: float,
        y_min: float,
        y_max: float,
        sp: float,
        stem_up: bool,
        beams: int,
        is_grace: bool,
    ):
        """繪製單獨（無符槓群組）音符之符幹與流線型貝茲弧形符尾。"""
        rx = sp * (0.38 if is_grace else 0.54)
        stem_len = sp * (2.25 if is_grace else 3.15)
        col = QColor(18, 20, 24)
        p.setPen(QPen(col, 1.5 if is_grace else 1.85))
        if stem_up:
            sx = nx + rx - 0.8
            y_end = y_min - stem_len
            p.drawLine(QPointF(sx, y_max), QPointF(sx, y_end))
            # 倚音斜線
            if is_grace:
                p.drawLine(QPointF(sx - sp * 0.35, y_end + sp * 0.9), QPointF(sx + sp * 0.55, y_end + sp * 0.25))
            # 弧形符尾（8/16/32 分孤立音符）
            for b_i in range(beams):
                fy = y_end + b_i * (sp * 0.52)
                fp = QPainterPath()
                fp.moveTo(sx, fy)
                fp.cubicTo(sx + sp * 0.18, fy + sp * 0.55, sx + sp * 0.95, fy + sp * 0.72, sx + sp * 0.62, fy + sp * 1.48)
                fp.cubicTo(sx + sp * 0.72, fy + sp * 0.95, sx + sp * 0.22, fy + sp * 0.65, sx, fy + sp * 0.34)
                fp.closeSubpath()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(col))
                p.drawPath(fp)
        else:
            sx = nx - rx + 0.8
            y_end = y_max + stem_len
            p.drawLine(QPointF(sx, y_min), QPointF(sx, y_end))
            if is_grace:
                p.drawLine(QPointF(sx - sp * 0.35, y_end - sp * 0.9), QPointF(sx + sp * 0.55, y_end - sp * 0.25))
            for b_i in range(beams):
                fy = y_end - b_i * (sp * 0.52)
                fp = QPainterPath()
                fp.moveTo(sx, fy)
                fp.cubicTo(sx + sp * 0.18, fy - sp * 0.55, sx + sp * 0.95, fy - sp * 0.72, sx + sp * 0.62, fy - sp * 1.48)
                fp.cubicTo(sx + sp * 0.72, fy - sp * 0.95, sx + sp * 0.22, fy - sp * 0.65, sx, fy - sp * 0.34)
                fp.closeSubpath()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(col))
                p.drawPath(fp)

    @staticmethod
    def _draw_rest(p: QPainter, nx: float, sy_top: float, sp: float, dur_beats: float):
        """以向量幾何路徑繪製出版級全休止、二分休止、四分休止、八分與十六分休止符。"""
        col = QColor(22, 24, 30)
        if dur_beats >= 3.5:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawRect(QRectF(nx - sp * 0.48, sy_top + sp, sp * 0.96, sp * 0.46))
        elif dur_beats >= 1.75:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col))
            p.drawRect(QRectF(nx - sp * 0.48, sy_top + sp * 1.54, sp * 0.96, sp * 0.46))
        elif dur_beats >= 0.8:
            # 四分休止符：經典閃電 C 弧向量路徑（免字型亂碼）
            path = QPainterPath()
            path.moveTo(nx - sp * 0.18, sy_top + sp * 0.85)
            path.lineTo(nx + sp * 0.28, sy_top + sp * 1.48)
            path.lineTo(nx - sp * 0.22, sy_top + sp * 2.08)
            path.lineTo(nx + sp * 0.26, sy_top + sp * 2.68)
            path.cubicTo(nx - sp * 0.22, sy_top + sp * 2.52, nx - sp * 0.30, sy_top + sp * 3.05, nx + sp * 0.10, sy_top + sp * 3.25)
            p.setPen(QPen(col, max(2.2, sp * 0.18), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        else:
            # 八分／十六分休止符：圓點勾首＋斜落筆幹
            n_hooks = 2 if dur_beats < 0.36 else 1
            p.setPen(QPen(col, max(1.8, sp * 0.13), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(nx + sp * 0.28, sy_top + sp * 1.45), QPointF(nx - sp * 0.22, sy_top + sp * 3.15))
            for h_i in range(n_hooks):
                hy = sy_top + sp * (1.55 + h_i * 0.72)
                hx = nx + sp * (0.24 - h_i * 0.14)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(col))
                p.drawEllipse(QPointF(hx - sp * 0.36, hy), sp * 0.20, sp * 0.20)
                p.setPen(QPen(col, max(1.6, sp * 0.12)))
                p.setBrush(Qt.BrushStyle.NoBrush)
                hp = QPainterPath()
                hp.moveTo(hx - sp * 0.32, hy + sp * 0.08)
                hp.quadTo(hx - sp * 0.02, hy + sp * 0.25, hx, hy - sp * 0.08)
                p.drawPath(hp)
