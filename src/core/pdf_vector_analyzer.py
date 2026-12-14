"""數位向量 PDF 音樂字型結構解析引擎 (PDFVectorAnalyzer)

專為 MuseScore / Finale / Sibelius / LilyPond 匯出之向量 PDF 樂譜設計：
直接透過 PyMuPDF 讀取內嵌向量五線譜線 (`page.get_drawings()`) 與 SMuFL / Emmentaler (MScore) 音樂字型字元座標 (`page.get_text("rawdict")`)，
自動辨識：
1. 鋼琴雙手大譜表（Grand Staff）成對系統與跨行小節線
2. 高音譜號 (𝄞) / 低音譜號 (𝄢)
3. 調號升降記號數量（如 4♯ = F#, C#, G#, D#）與小節內臨時記號（♯ / ♭ / ♮ / 𝄪）
4. 拍號（C = 4/4、₵ = 2/2、2/4、3/4、4/4、6/8）
5. 全音符 / 二分音符 / 四分音符 / 八分與三連音 / 垂直多音和弦（如左手八度）

若 PDF 為掃描圖檔（不含內嵌音樂字型），`analyze_pdf_document` 會回傳 None，由上層無縫切換回 OpenCV 影像 OMR。
"""

from dataclasses import dataclass, field
import math
import re
from typing import Dict, List, Optional, Tuple
import numpy as np

from src.core.expression_utils import (
    ExpressionDirective,
    apply_expression_directives,
    guess_instrument_from_text,
    parse_all_expressions_from_text,
    parse_expression_text,
    parse_tempo_marking,
    unify_score_part_names,
)
from src.core.score_analyzer import (
    MeasureInfo,
    NoteEvent,
    PageAnalysis,
    PlaybackMeasure,
    ScoreAnalysis,
    StaffInfo,
)
from src.core.symbolic_score_loader import (
    key_signature_map,
    _guess_instrument_timbre,
    _classify_nav_jump,
    _classify_nav_marker,
)

# 同時支援標準 SMuFL (Bravura/Leland/Dorico)、MuseScore 舊版 Emmentaler/MScore PUA、
# 以及 Finale Maestro / Petrucci / Sonata / Sibelius Opus 編碼 (0xF000..0xF0FF)
_LEGACY_MUSIC_FONT_KEYS = (
    "maestro", "petrucci", "sonata", "opus", "engraver", "helsinki", "november", "chaconne", "jazzmusic",
)
_TREBLE_CLEFS = {0xE050, 0xE19E, 0x1D11E, 0xF026}
_BASS_CLEFS = {0xE062, 0xE19C, 0x1D122, 0xF03F}
_C_CLEFS = {0xE05C, 0xE05D, 0xE19A, 0xE19B, 0x1D121, 0xF042}
_FERMATAS = {0xE4C0, 0xE4C1, 0xE4C2, 0xE4C3, 0xE4C4, 0xE4C5, 0xE4C6, 0xE4C7, 0xE158, 0xE159, 0xF055, 0xF075}
_TRILL_GLYPHS = {
    0xE566,
    0xE59D, 0xE59E, 0xE59F, 0xE5A0, 0xE5A1, 0xE5A2, 0xE5A3, 0xE5A4,
    0xEAA4, 0xE17C, 0xF0D9, 0xF07E,
}
_UPPER_MORDENT_GLYPHS = {0xE56C, 0xE56E, 0xE570, 0xE182, 0xF06D}
_LOWER_MORDENT_GLYPHS = {0xE56D, 0xE56F, 0xE571, 0xE183, 0xF04D}
_TURN_GLYPHS = {0xE567, 0xE180, 0xF054}
_INV_TURN_GLYPHS = {0xE568, 0xE569, 0xE181}
_ARPEGGIO_GLYPHS = {0xEAA9, 0xEAAA, 0xEAAB, 0xE189, 0xF067}
_DOWNBOW_GLYPHS = {0xE610, 0xE611, 0xE167, 0xF0B2}
_UPBOW_GLYPHS = {0xE612, 0xE613, 0xE168, 0xF0B3}
_HARMONIC_GLYPHS = {0xE614, 0xE169, 0xF06F}
_LH_PIZZ_GLYPHS = {0xE633, 0xE5E7, 0xE16A}
_SEGNO_GLYPHS = {0xE047, 0xE10B, 0xF025}
_CODA_GLYPHS = {0xE048, 0xE049, 0xE10C, 0xF0DE}
_TREMOLO_HEAVY_GLYPHS = {0xE221, 0xE222, 0xE223, 0xE226, 0xE227}
_ACCENT_GLYPHS = {0xE4A0, 0xE4A1, 0xE4AC, 0xE4AD, 0xE150, 0xE151, 0xF03E}
_STACCATO_GLYPHS = {0xE4A2, 0xE4A3, 0xE4A8, 0xE4A9, 0xE152, 0xE153}
_TENUTO_GLYPHS = {0xE4A4, 0xE4A5, 0xE154, 0xE155, 0xF05F}
_SHARPS = {0xE262, 0xE10E, 0x266F, 0xF023}
_FLATS = {0xE260, 0xE10D, 0xE111, 0xE114, 0x266D, 0xF062}
_NATURALS = {0xE261, 0xE113, 0x266E, 0xF06E}
_DOUBLE_SHARPS = {0xE263, 0xE11C, 0xF0DC}
_DOUBLE_FLATS = {0xE264, 0xE11B, 0xF0BA}
_COMMON_TIME = {0xE08A, 0xE09A, 0xF063}
_CUT_TIME = {0xE08B, 0xE09B, 0xF043}
_NOTEHEAD_SOLID = {0xE0A4, 0xE12D, 0xF0CF, 0xF0F4}
_NOTEHEAD_HALF = {0xE0A3, 0xE12C, 0xF0FA, 0xF068}
_NOTEHEAD_WHOLE = {0xE0A2, 0xE12B, 0xF077}
_AUG_DOTS = {0xE1E7, 0xE127, 0xF02E}
_REPEAT_COMBINED_DOTS = {0xE040, 0xE041, 0xE042, 0xE043}
_REPEAT_SINGLE_DOT_DEDICATED = {0xE044}
_ALL_NOTEHEADS = _NOTEHEAD_SOLID | _NOTEHEAD_HALF | _NOTEHEAD_WHOLE

# 休止符字型編碼（同時相容標準 SMuFL、MuseScore MScore 與 Finale Maestro/Opus）
_REST_WHOLE = {0xE4E3, 0xE100, 0xF0B7}
_REST_HALF = {0xE4E4, 0xE101, 0xF0EE}
_REST_QUARTER = {0xE4E5, 0xE107, 0xF0CE}
_REST_EIGHTH = {0xE4E6, 0xE109, 0xF0E4}
_REST_16TH = {0xE4E7, 0xE10A, 0xF0C5}
_NON_WHOLE_RESTS = _REST_HALF | _REST_QUARTER | _REST_EIGHTH | _REST_16TH
_ALL_RESTS = _REST_WHOLE | _NON_WHOLE_RESTS
_FLAG_EIGHTH = {0xE240, 0xE241, 0xE190, 0xE194, 0xF06A, 0xF04A}
_FLAG_16TH = {0xE242, 0xE243, 0xE191, 0xE195, 0xF06B, 0xF04B}

# LilyPond Emmentaler PostScript 字形名稱 -> 標準 SMuFL 編碼對照表
# （支援 Mutopia Project 與所有 LilyPond 匯出之向量 PDF 樂譜 100% 精準解析！）
_EMMENTALER_GLYPH_TO_SMUFL: Dict[str, int] = {
    "noteheads.s2": 0xE0A4,
    "noteheads.s1": 0xE0A3,
    "noteheads.s0": 0xE0A2,
    "noteheads.sM1": 0xE0A0,
    "clefs.G": 0xE050,
    "clefs.G_change": 0xE050,
    "clefs.F": 0xE062,
    "clefs.F_change": 0xE062,
    "clefs.C": 0xE05C,
    "clefs.C_change": 0xE05C,
    "accidentals.sharp": 0xE262,
    "accidentals.2": 0xE262,
    "accidentals.flat": 0xE260,
    "accidentals.M2": 0xE260,
    "accidentals.natural": 0xE261,
    "accidentals.0": 0xE261,
    "accidentals.doublesharp": 0xE263,
    "accidentals.4": 0xE263,
    "accidentals.flatflat": 0xE264,
    "accidentals.M4": 0xE264,
    "dots.dot": 0xE1E7,
    "rests.0": 0xE4E3,
    "rests.0o": 0xE4E3,
    "rests.1": 0xE4E4,
    "rests.1o": 0xE4E4,
    "rests.2": 0xE4E5,
    "rests.2classical": 0xE4E5,
    "rests.2z": 0xE4E5,
    "rests.3": 0xE4E6,
    "rests.4": 0xE4E7,
    "rests.5": 0xE4E8,
    "flags.u3": 0xE240,
    "flags.d3": 0xE241,
    "flags.u4": 0xE242,
    "flags.d4": 0xE243,
    "flags.u5": 0xE244,
    "flags.d5": 0xE245,
    "timesig.C44": 0xE08A,
    "timesig.C22": 0xE08B,
    "scripts.staccato": 0xE4A2,
    "scripts.staccatissimo": 0xE4A8,
    "scripts.ufermata": 0xE4C0,
    "scripts.dfermata": 0xE4C1,
    "scripts.trill": 0xE566,
    "scripts.trill_element": 0xEAA4,
    "scripts.prall": 0xE56C,
    "scripts.mordent": 0xE56D,
    "scripts.prallprall": 0xE56E,
    "scripts.prallmordent": 0xE56F,
    "scripts.upprall": 0xE570,
    "scripts.downprall": 0xE571,
    "scripts.sforzato": 0xE4A0,
    "scripts.umarcato": 0xE4AC,
    "scripts.dmarcato": 0xE4AD,
    "scripts.tenuto": 0xE4A4,
    "scripts.turn": 0xE567,
    "scripts.reverseturn": 0xE568,
    "scripts.slashturn": 0xE569,
    "scripts.arpeggio": 0xEAA9,
    "scripts.arpeggio.arrow.M1": 0xEAAB,
    "scripts.downbow": 0xE610,
    "scripts.upbow": 0xE612,
    "scripts.flageolet": 0xE614,
    "scripts.stopped": 0xE633,
    "scripts.segno": 0xE047,
    "scripts.coda": 0xE048,
    "scripts.varcoda": 0xE049,
    "zero": 0xE080,
    "one": 0xE081,
    "two": 0xE082,
    "three": 0xE083,
    "four": 0xE084,
    "five": 0xE085,
    "six": 0xE086,
    "seven": 0xE087,
    "eight": 0xE088,
    "nine": 0xE089,
}

# 拍號數字字型 (SMuFL 0xE080..0xE089 / ASCII '0'..'9' / Maestro PUA 0xF030..0xF039)
_TS_DIGITS: Dict[int, int] = {}
for _d in range(10):
    _TS_DIGITS[0xE080 + _d] = _d
    _TS_DIGITS[0x0030 + _d] = _d
    _TS_DIGITS[0xF030 + _d] = _d

_LETTER_NAMES = ("C", "D", "E", "F", "G", "A", "B")
_LETTER_SEMITONES = (0, 2, 4, 5, 7, 9, 11)


@dataclass
class _Glyph:
    code: int
    x: float
    y: float
    x0: float
    y0: float
    x1: float
    y1: float
    font: str = ""


@dataclass
class _VecStaff:
    y_lines: List[float]
    x_left: float
    x_right: float
    sp: float
    clef: str = "treble"
    key_fifths: int = 0
    time_sig: Optional[str] = None
    header_end_x: float = 0.0
    barlines_x: List[float] = field(default_factory=list)
    system_index: int = -1
    paired_local_idx: Optional[int] = None

    @property
    def y_top(self) -> float:
        return self.y_lines[0]

    @property
    def y_bot(self) -> float:
        return self.y_lines[4]


def _guess_pdf_part_timbre(label: str, clef: str = "treble") -> str:
    """從 PDF 譜頭左側或標題樂器名稱（含繁簡中、英義德法文與常見縮寫）推斷 SoundFont 樂器音色"""
    _, imb = guess_instrument_from_text(label or "", clef=clef)
    return imb


def _step_to_pitch(
    step: int,
    clef: str,
    key_fifths: int,
    acc_override: Optional[int] = None,
    show_natural: bool = False,
) -> Tuple[int, str]:
    """將半間階數 (0 = 底線: 高音 E4 / 中音 F3 / 次中音 D3 / 低音 G2) 轉為精準 (MIDI, 音名)，自動套用調號與臨時記號"""
    if clef == "bass":
        base_diatonic = 2 * 7 + 4  # G2 = 18
    elif clef == "alto":
        base_diatonic = 3 * 7 + 3  # F3 = 24 (第 3 線 = C4)
    elif clef == "tenor":
        base_diatonic = 3 * 7 + 1  # D3 = 22 (第 4 線 = C4)
    else:
        base_diatonic = 4 * 7 + 2  # E4 = 30
    abs_d = base_diatonic + int(step)
    octave = abs_d // 7
    deg = abs_d % 7
    ks = key_signature_map(key_fifths)
    eff_acc = ks[deg] if acc_override is None else int(acc_override)
    midi = (octave + 1) * 12 + _LETTER_SEMITONES[deg] + eff_acc
    midi = max(21, min(108, midi))

    if eff_acc == 2:
        acc_str = "##"
    elif eff_acc == 1:
        acc_str = "#"
    elif eff_acc == -1:
        acc_str = "b"
    elif eff_acc == -2:
        acc_str = "bb"
    elif show_natural:
        acc_str = "♮"
    else:
        acc_str = ""

    if acc_str == "♮":
        return midi, f"♮{_LETTER_NAMES[deg]}{octave}"
    return midi, f"{_LETTER_NAMES[deg]}{acc_str}{octave}"


class PDFVectorAnalyzer:
    """從含內嵌音樂字型的數位向量 PDF 直接萃取大譜表、調號、拍號與雙手精準音符"""

    @classmethod
    def analyze_pdf_document(
        cls,
        doc,
        beats_per_measure: float = 4.0,
        enable_repeats: bool = True,
    ) -> Optional[ScoreAnalysis]:
        """若 PDF 內含向量音樂字型，回傳完整 ScoreAnalysis；否則回傳 None（交由影像 OMR）"""
        if doc is None or doc.page_count <= 0:
            return None

        # 先快篩第一頁是否含內嵌音樂符頭字元
        p0_glyphs = cls._extract_glyphs(doc[0])
        n_heads_p0 = sum(1 for g in p0_glyphs if g.code in _ALL_NOTEHEADS)
        if n_heads_p0 < 6:
            return None

        analysis = ScoreAnalysis(
            beats_per_measure=beats_per_measure,
            enable_repeats=enable_repeats,
            source_format="pdf_vector",
        )
        cur_beat = 0.0
        cur_measure = 0
        cur_ev_idx = 0
        global_sys_idx = 0

        # 記錄第一行辨識到的調號/拍號與首系統聲部名稱供跨系統/跨頁延續（即使後續系統隱藏空行或改用縮寫/異語，仍對應同一個標準樂器名！）
        carry_key_fifths = 0
        carry_beats = beats_per_measure
        carry_time_sig = ""
        ts_beats_map = {
            "2/4": 2.0, "3/4": 3.0, "4/4": 4.0, "2/2": 4.0,
            "3/8": 1.5, "6/8": 3.0, "9/8": 4.5, "12/8": 6.0, "5/4": 5.0,
        }
        carry_part_meta: List[Tuple[str, str]] = []  # [(part_name, instrument_timbre), ...]
        canon_name_by_key: Dict[Tuple[str, str], str] = {}  # (timbre, hand_suffix) -> canonical_part_name
        all_directives: List[ExpressionDirective] = []

        for page_idx in range(doc.page_count):
            page = doc[page_idx]
            pw = float(page.rect.width)
            ph = float(page.rect.height)
            glyphs = p0_glyphs if page_idx == 0 else cls._extract_glyphs(page)
            h_segs, v_segs = cls._extract_line_segments(page)

            staves = cls._group_staff_lines(h_segs, pw, ph)
            if not staves:
                analysis.pages.append(PageAnalysis(page_idx, int(round(pw)), int(round(ph)), 0.0))
                continue

            left_labels = cls._extract_left_staff_labels(page, staves)

            # 偵測大譜表或多種樂器重奏總譜系統（2 行鋼琴大譜表或 N 行跨行貫穿小節線總譜）
            sys_groups = cls._group_systems(staves, v_segs)
            is_multi_page = any(len(g) >= 2 for g in sys_groups)
            if is_multi_page:
                analysis.is_grand_staff = True

            page_noteheads = [g for g in glyphs if g.code in _ALL_NOTEHEADS]

            # 為每行五線譜識別譜號、調號、拍號與嚴格小節線（杜絕 M3 左手 A1+A2 與 M13 右手底線 E4 符幹誤判為小節線！）
            for grp in sys_groups:
                sys_top = staves[grp[0]].y_top
                sys_bot = staves[grp[-1]].y_bot
                is_multi_sys = len(grp) >= 2
                for s_i in grp:
                    st = staves[s_i]
                    cls._parse_staff_header(st, glyphs, carry_key_fifths)
                    if st.key_fifths != 0:
                        carry_key_fifths = st.key_fifths
                    if st.time_sig and analysis.detected_time_sig is None:
                        analysis.detected_time_sig = st.time_sig
                        if st.time_sig in ts_beats_map:
                            carry_time_sig = st.time_sig
                            carry_beats = ts_beats_map[st.time_sig]
                            analysis.beats_per_measure = carry_beats
                    cls._find_staff_barlines(
                        st,
                        v_segs,
                        sys_top=sys_top,
                        sys_bot=sys_bot,
                        is_multi_staff=is_multi_sys,
                        noteheads=page_noteheads,
                        sys_staves=[staves[k_g] for k_g in grp] if is_multi_sys else None,
                    )

            if page_idx == 0:
                analysis.detected_key_fifths = carry_key_fifths

            # 將同一 System 的所有行小節線對齊
            cls._align_system_barlines(staves, sys_groups)
            volta_markers = cls._extract_volta_markers(page)

            # 將音符、休止符、臨時記號與曲中換譜號歸屬到對應五線譜
            staff_glyphs: List[List[_Glyph]] = [[] for _ in staves]
            for g in glyphs:
                if g.code in (
                    _ALL_NOTEHEADS | _ALL_RESTS | _SHARPS | _FLATS | _NATURALS
                    | _DOUBLE_SHARPS | _DOUBLE_FLATS | _AUG_DOTS
                    | _REPEAT_COMBINED_DOTS | _REPEAT_SINGLE_DOT_DEDICATED
                    | _TREBLE_CLEFS | _BASS_CLEFS | _C_CLEFS
                ):
                    best_i = cls._assign_glyph_to_staff(g, staves)
                    if best_i is not None:
                        staff_glyphs[best_i].append(g)

            page_res = PageAnalysis(
                page_index=page_idx,
                width=int(round(pw)),
                height=int(round(ph)),
                skew_angle=0.0,
                detected_time_sig=analysis.detected_time_sig,
                detected_key_fifths=carry_key_fifths,
                is_grand_staff=is_multi_page,
            )

            # 建立 StaffInfo 清單
            staff_infos: List[StaffInfo] = []
            for s_i, st in enumerate(staves):
                si = StaffInfo(
                    page_index=page_idx,
                    staff_index=s_i,
                    y_top_norm=st.y_top / ph,
                    y_bot_norm=st.y_bot / ph,
                    x_left_norm=st.x_left / pw,
                    x_right_norm=st.x_right / pw,
                    spacing_norm=st.sp / ph,
                    barlines_norm=[bx / pw for bx in st.barlines_x],
                    clef=st.clef,
                    key_fifths=st.key_fifths,
                    paired_staff_index=st.paired_local_idx,
                )
                staff_infos.append(si)

            # 依 System 群組迭代（支援單行、2 行鋼琴大譜表及 N 行多樂器重奏總譜）
            for grp in sys_groups:
                raw_lbls = [left_labels.get(s_i, "") for s_i in grp]
                has_non_piano_lbl = any(
                    lb and "piano" not in lb.lower() and "鋼琴" not in lb and lb.lower().rstrip(".") not in ("pno", "pf")
                    for lb in raw_lbls
                )
                is_piano_pair = (
                    len(grp) == 2
                    and staves[grp[0]].clef == "treble"
                    and staves[grp[1]].clef == "bass"
                    and not has_non_piano_lbl
                    and not (len(carry_part_meta) == 2 and any(m[0] not in ("右手 RH", "左手 LH") for m in carry_part_meta))
                )
                cur_sys_meta: List[Tuple[str, str]] = []
                for pos_in_sys, s_i in enumerate(grp):
                    staff_infos[s_i].system_index = global_sys_idx
                    staff_infos[s_i].system_staff_indices = list(grp)
                    lbl_txt = raw_lbls[pos_in_sys]
                    if len(grp) == 1:
                        p_imb = _guess_pdf_part_timbre(lbl_txt, staves[s_i].clef) if lbl_txt else ""
                        h_suf_1 = "RH" if lbl_txt.endswith(" RH") else ("LH" if lbl_txt.endswith(" LH") else "")
                        p_nm = canon_name_by_key[(p_imb, h_suf_1)] if (p_imb and (p_imb, h_suf_1) in canon_name_by_key) else lbl_txt
                    elif is_piano_pair:
                        p_nm = "右手 RH" if pos_in_sys == 0 else "左手 LH"
                        p_imb = "鋼琴"
                    elif len(carry_part_meta) == len(grp):
                        # 第二行以後的系統：若與首系統聲部數一致，縮寫（如 Vn./Pno./Vio./Vc.1/Vla.）或不同語言同樂器一律統一沿用首系統主名稱與音色！
                        canon_nm, canon_imb = carry_part_meta[pos_in_sys]
                        lbl_imb = _guess_pdf_part_timbre(lbl_txt, staves[s_i].clef) if lbl_txt else ""
                        if lbl_txt and lbl_imb and canon_imb and lbl_imb != canon_imb:
                            # 僅當樂曲中段明確切換為不同樂器（如長笛改吹短笛/雙簧管）才採用新樂器名
                            p_nm = lbl_txt
                            p_imb = lbl_imb
                        else:
                            p_nm = canon_nm
                            p_imb = canon_imb or lbl_imb
                    elif lbl_txt:
                        p_imb = _guess_pdf_part_timbre(lbl_txt, staves[s_i].clef)
                        h_suf = "RH" if lbl_txt.endswith(" RH") else ("LH" if lbl_txt.endswith(" LH") else "")
                        # 僅當該 (音色, 手別) 在先前系統中對應唯一聲部時才合併縮寫／異語（避免首系統 Cello + Cello 2 被誤合併成同一個名稱！）
                        c_hit = canon_name_by_key.get((p_imb, h_suf)) if (carry_part_meta and p_imb) else None
                        if c_hit:
                            p_nm = c_hit
                        else:
                            p_nm = lbl_txt
                    else:
                        # 未標示樂器之通用規則：
                        # - 3 行系統（主奏 + 雙行伴奏）：下兩行預設為鋼琴伴奏 RH / LH（與前奏 2 行鋼琴無縫統一）
                        # - 一般多行系統：主奏 (pos == 0) 留空音色跟隨 App 樂器設定，伴奏 (pos >= 1) 預設為鋼琴（中音譜號為中提琴）
                        # - 不將譜號（高音/低音）拼入聲部名，避免曲中換譜號產生重複聲部！
                        if len(grp) == 3 and pos_in_sys in (1, 2) and not raw_lbls[1] and not raw_lbls[2]:
                            h_k = "RH" if pos_in_sys == 1 else "LH"
                            p_imb = "鋼琴"
                            p_nm = canon_name_by_key.get(("鋼琴", h_k)) or ("右手 RH" if pos_in_sys == 1 else "左手 LH")
                        elif pos_in_sys == 0:
                            p_imb = ""
                            p_nm = "主奏"
                        elif staves[s_i].clef == "alto":
                            p_imb = "中提琴"
                            p_nm = "中提琴"
                        else:
                            p_imb = "鋼琴"
                            p_nm = f"伴奏 {pos_in_sys}"
                    staff_infos[s_i].part_name = p_nm
                    staff_infos[s_i].instrument_timbre = p_imb
                    cur_sys_meta.append((p_nm, p_imb))

                # 系統完成後才登錄標準表（若同系統有兩個同音色不同名聲部如 Cello / Cello 2，標記為 None 避免誤併）
                for p_nm_c, p_imb_c in cur_sys_meta:
                    if p_imb_c and p_nm_c:
                        h_suf_c = "RH" if p_nm_c.endswith(" RH") else ("LH" if p_nm_c.endswith(" LH") else "")
                        k_c = (p_imb_c, h_suf_c)
                        if k_c not in canon_name_by_key:
                            canon_name_by_key[k_c] = p_nm_c
                        elif canon_name_by_key[k_c] != p_nm_c:
                            canon_name_by_key[k_c] = None

                if not carry_part_meta and len(grp) >= 2:
                    carry_part_meta = cur_sys_meta

                # 支援曲中系統開頭換拍號（例如第 3 頁 [4] Frischka 由 4/4 轉 2/4）
                sys_ts = next((staves[s_i].time_sig for s_i in grp if staves[s_i].time_sig), None)
                if sys_ts and sys_ts in ts_beats_map:
                    carry_time_sig = sys_ts
                    carry_beats = ts_beats_map[sys_ts]

                edges_x = cls._measure_edges(staves[grp[0]])
                n_m = max(0, len(edges_x) - 1)
                for m_k in range(n_m):
                    cur_measure += 1
                    mx1, mx2 = edges_x[m_k], edges_x[m_k + 1]
                    # 支援小節中段換拍號（緊接前一條小節線 mx1 右側出現新拍號字元，排除行尾預告拍號）
                    if m_k > 0:
                        lead_st = staves[grp[0]]
                        if mx1 < lead_st.x_right - lead_st.sp * 4.5:
                            mid_ts = cls._detect_time_sig_in_xrange(
                                lead_st, glyphs, mx1 - lead_st.sp * 0.4, min(mx2 - lead_st.sp * 1.2, mx1 + lead_st.sp * 5.2)
                            )
                            if mid_ts and mid_ts in ts_beats_map:
                                carry_time_sig = mid_ts
                                carry_beats = ts_beats_map[mid_ts]
                    eff_m_beats = carry_beats
                    if cur_measure == 1 and n_m >= 2:
                        eff_m_beats = cls._estimate_pickup_measure_beats(
                            staves=staves,
                            staff_glyphs=staff_glyphs,
                            grp=grp,
                            mx1=mx1,
                            mx2=mx2,
                            edges_x=edges_x,
                            carry_beats=carry_beats,
                        )
                    m_beat_start = cur_beat
                    m_beat_end = cur_beat + eff_m_beats
                    hand_tags = [
                        ("RH" if pos_in_sys == 0 else "LH") if is_piano_pair else (f"P{pos_in_sys + 1}" if len(grp) >= 2 else "")
                        for pos_in_sys in range(len(grp))
                    ]
                    m_infos, combined = cls._build_system_measure_events(
                        staves=staves,
                        staff_glyphs=staff_glyphs,
                        staff_infos=staff_infos,
                        grp=grp,
                        hand_tags=hand_tags,
                        page_index=page_idx,
                        measure_number=cur_measure,
                        mx1=mx1,
                        mx2=mx2,
                        m_beat_start=m_beat_start,
                        beats_per_measure=eff_m_beats,
                        pw=pw,
                        ph=ph,
                        system_index=global_sys_idx,
                    )
                    rep_s, rep_e = cls._detect_measure_repeats(
                        staves=staves,
                        staff_glyphs=staff_glyphs,
                        grp=grp,
                        mx1=mx1,
                        mx2=mx2,
                        is_first_in_sys=(m_k == 0),
                    )
                    volta_num = cls._detect_measure_volta(
                        staves=staves,
                        grp=grp,
                        mx1=mx1,
                        mx2=mx2,
                        volta_markers=volta_markers,
                    )
                    for m_info in m_infos:
                        m_info.time_sig = carry_time_sig
                        m_info.repeat_start = rep_s
                        m_info.repeat_end = rep_e
                        m_info.volta_ending = volta_num
                    for ne in combined:
                        ne.repeat_start = rep_s
                        ne.repeat_end = rep_e
                    lead_m_info = m_infos[0] if m_infos else None
                    for s_i, m_info in zip(grp, m_infos):
                        staff_infos[s_i].measures.append(m_info)

                    combined.sort(
                        key=lambda e: (round(e.beat_offset, 4), e.staff_index, e.is_rest),
                    )
                    for ne in combined:
                        cur_ev_idx += 1
                        ne.event_index = cur_ev_idx
                        page_res.events.append(ne)
                        analysis.events.append(ne)

                    if lead_m_info is not None:
                        analysis.playback_measures.append(
                            PlaybackMeasure(measure=lead_m_info, beat_start=m_beat_start, beat_end=m_beat_end, repeat_pass=1)
                        )
                    cur_beat = m_beat_end
                global_sys_idx += 1

            page_res.staves = staff_infos
            page_directives, page_bpm, page_inst_lbl, page_inst_imb = cls._extract_page_expressions_and_tempo(
                page=page,
                glyphs=glyphs,
                staves=staves,
                sys_groups=sys_groups,
                staff_infos=staff_infos,
                page_events=page_res.events,
                pw=pw,
                ph=ph,
                is_first_page=(page_idx == 0),
            )
            all_directives.extend(page_directives)
            if page_bpm and analysis.detected_bpm is None:
                analysis.detected_bpm = page_bpm
                page_res.detected_bpm = page_bpm
            if page_inst_imb and not analysis.detected_instrument_timbre:
                analysis.detected_instrument_label = page_inst_lbl
                analysis.detected_instrument_timbre = page_inst_imb
                page_res.detected_instrument_label = page_inst_lbl
                page_res.detected_instrument_timbre = page_inst_imb
            analysis.pages.append(page_res)

        if not analysis.has_staves or not analysis.events:
            return None

        # 單一樂器獨奏譜：若從首頁左上標題或譜頭左側偵測到獨奏樂器，同步寫入所有 StaffInfo 與 NoteEvent
        if not analysis.is_grand_staff:
            if not analysis.detected_instrument_timbre:
                for p_o in analysis.pages:
                    for st_o in p_o.staves:
                        if st_o.instrument_timbre and st_o.instrument_timbre != "鋼琴":
                            analysis.detected_instrument_timbre = st_o.instrument_timbre
                            analysis.detected_instrument_label = st_o.part_name or st_o.instrument_timbre
                            break
                    if analysis.detected_instrument_timbre:
                        break
            if analysis.detected_instrument_timbre and analysis.detected_instrument_timbre != "鋼琴":
                for p_o in analysis.pages:
                    for st_o in p_o.staves:
                        if not st_o.instrument_timbre:
                            st_o.instrument_timbre = analysis.detected_instrument_timbre
                            st_o.part_name = analysis.detected_instrument_label or analysis.detected_instrument_timbre
                    for ev_o in p_o.events:
                        ev_o.instrument_timbre = analysis.detected_instrument_timbre
                        ev_o.part_name = analysis.detected_instrument_label or analysis.detected_instrument_timbre

        analysis.total_beats = cur_beat
        analysis.total_measures = cur_measure
        unify_score_part_names(analysis)
        analysis.expression_directives = list(all_directives)
        apply_expression_directives(
            analysis.events,
            all_directives,
            beats_per_measure=analysis.beats_per_measure,
            base_bpm=float(analysis.detected_bpm or 100.0),
        )
        # 若任一小節偵測到反覆記號 (||: / :||) 或結構跳躍 (D.C. / D.S.)，自動展開演奏時間軸（所有向量 PDF 通用！）
        has_any_repeat = any(
            m.repeat_start or m.repeat_end or bool(m.nav_jump)
            for p_o in analysis.pages
            for st_o in p_o.staves
            for m in st_o.measures
        )
        if has_any_repeat:
            from src.core.score_analyzer import ScoreAnalyzer
            ScoreAnalyzer.rebuild_timeline(
                analysis,
                beats_per_measure=analysis.beats_per_measure,
                enable_repeats=True,
            )
        return analysis

    @classmethod
    def _extract_page_expressions_and_tempo(
        cls,
        page,
        glyphs: List[_Glyph],
        staves: List[_VecStaff],
        sys_groups: List[List[int]],
        staff_infos: List[StaffInfo],
        page_events: List[NoteEvent],
        pw: float,
        ph: float,
        is_first_page: bool = False,
    ) -> Tuple[List[ExpressionDirective], Optional[int], str, str]:
        """擷取單頁向量 PDF 之強弱記號 (pp..ff/sfz)、文字術語 (pianissimo/cresc./dim.)、
        漸強漸弱開口線 (< / >)、延長記號 (𝄐)、跳音/保持音、速度術語與首頁樂器標示"""
        directives: List[ExpressionDirective] = []
        detected_bpm: Optional[int] = None
        detected_inst_lbl = ""
        detected_inst_imb = ""
        if not staves or not sys_groups:
            return directives, detected_bpm, detected_inst_lbl, detected_inst_imb

        sp0 = staves[0].sp
        # 建立每個 System 的垂直範圍與時間映射輔助
        sys_meta = []
        for grp in sys_groups:
            s_top = staves[grp[0]].y_top
            s_bot = staves[grp[-1]].y_bot
            x_left = staves[grp[0]].x_left
            sys_idx = staff_infos[grp[0]].system_index
            sys_ms = staff_infos[grp[0]].measures
            sys_evs = [e for e in page_events if e.system_index == sys_idx and not e.is_rest]
            sys_meta.append((sys_idx, s_top, s_bot, x_left, sys_ms, sys_evs))

        def match_system(y_val: float):
            best = None
            best_d = 1e9
            for item in sys_meta:
                _, s_top, s_bot, _, _, _ = item
                if s_top <= y_val <= s_bot:
                    d = 0.0
                else:
                    d = min(abs(y_val - s_top), abs(y_val - s_bot))
                if d <= sp0 * 9.5 and d < best_d:
                    best_d = d
                    best = item
            return best

        def x_to_beat(x_px: float, sys_item, snap_note: bool = False) -> Optional[float]:
            _, _, _, _, sys_ms, sys_evs = sys_item
            xn = x_px / max(1.0, pw)
            if snap_note and sys_evs:
                nearest = min(sys_evs, key=lambda e: abs(e.x_norm - xn))
                if abs(nearest.x_norm - xn) <= (sp0 * 3.2) / max(1.0, pw):
                    return nearest.beat_offset
            if not sys_ms:
                return None
            for m in sys_ms:
                if m.x_start_norm - 0.01 <= xn <= m.x_end_norm + 0.01:
                    span_x = max(1e-4, m.x_end_norm - m.x_start_norm)
                    frac = max(0.0, min(0.99, (xn - m.x_start_norm) / span_x))
                    return m.beat_start + frac * (m.beat_end - m.beat_start)
            if xn < sys_ms[0].x_start_norm:
                return sys_ms[0].beat_start
            return sys_ms[-1].beat_end

        # 1. 解析文字與 SMuFL / Emmentaler 強弱符號 Span、速度標記與顫音記號
        try:
            raw = page.get_text("rawdict")
        except Exception:
            raw = {}
        em_maps_expr = PDFVectorAnalyzer._build_emmentaler_maps(page)

        numeric_bpm: Optional[int] = None
        word_bpm: Optional[int] = None
        top_sys_y = sys_meta[0][1]
        inst_candidates: List[Tuple[int, str, str]] = []  # (priority, lbl, imb)

        for blk in raw.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for line in blk.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                # 同時組裝整行可見文字（供首頁樂器標示與跨 Span 速度／表情辨識）
                line_bbox = line.get("bbox")
                line_vis_parts: List[str] = []
                for sp_o in spans:
                    s_txt = "".join(c.get("c", "") for c in sp_o.get("chars", [])).strip()
                    vis_s = "".join(ch for ch in s_txt if ord(ch) < 0xE000 or ord(ch) > 0xF8FF).strip()
                    if vis_s:
                        line_vis_parts.append(vis_s)
                line_vis_txt = " ".join(line_vis_parts).strip()
                if is_first_page and line_vis_txt and line_bbox:
                    lx0_h, ly0_h, lx1_h, ly1_h = [float(v) for v in line_bbox]
                    lcy_h = 0.5 * (ly0_h + ly1_h)
                    if lcy_h <= top_sys_y + sp0 * 2.0 and len(line_vis_txt) <= 36:
                        g_lbl, g_imb = guess_instrument_from_text(line_vis_txt)
                        if g_imb:
                            # 左上角獨立樂器標示列優先於置中大曲名
                            prio = 0 if lx0_h <= pw * 0.30 else 1
                            inst_candidates.append((prio, g_lbl or line_vis_txt, g_imb))
                    if word_bpm is None and (top_sys_y - sp0 * 10.0) <= lcy_h <= (top_sys_y + sp0 * 2.0):
                        wb_l = parse_tempo_marking(line_vis_txt)
                        if wb_l:
                            word_bpm = wb_l

                # 顫音記號 (tr / tr~~~~~) 偵測：支援 SMuFL 0xE566 + 0xEAA4、LilyPond Emmentaler scripts.trill 與純文字 'tr'
                for sp_tr in spans:
                    ch_tr = sp_tr.get("chars", [])
                    bb_tr = sp_tr.get("bbox")
                    if not ch_tr or not bb_tr:
                        continue
                    fnt_tr = str(sp_tr.get("font", ""))
                    em_cmap_tr = em_maps_expr.get(fnt_tr) or em_maps_expr.get(fnt_tr.split("+", 1)[-1])
                    codes_tr = [
                        (em_cmap_tr.get(ord(c.get("c", " ")), ord(c.get("c", " "))) if em_cmap_tr else ord(c.get("c", " ")))
                        for c in ch_tr
                    ]
                    txt_tr = "".join(c.get("c", "") for c in ch_tr).strip()
                    has_tr_glyph = any(cd in _TRILL_GLYPHS for cd in codes_tr)
                    is_tr_text = txt_tr.lower() in ("tr", "tr.")
                    if has_tr_glyph or is_tr_text:
                        tx0, ty0, tx1, ty1 = [float(v) for v in bb_tr]
                        tcy = 0.5 * (ty0 + ty1)
                        tcx = 0.5 * (tx0 + tx1)
                        tcx_n = tcx / max(1.0, pw)
                        snap_tol_n = (sp0 * 2.8) / max(1.0, pw)

                        # 跨系統候選搜尋：避免高音加線上方之 tr（如第 2 系統首音 A5 上方 tr）因略靠近上一個縮排系統下緣而被誤判！
                        best_sys_tr = None
                        best_st_i = 0
                        best_key = (1, 1e9)  # (0=於 tx 處有實體音符 / 1=無, 垂直距離)
                        best_snapped_b: Optional[float] = None
                        for sys_cand in sys_meta:
                            if tx1 < sys_cand[3] - sp0 * 0.5:
                                continue
                            if not (sys_cand[1] - sp0 * 6.5 <= tcy <= sys_cand[2] + sp0 * 6.5):
                                continue
                            grp_tr = next(
                                (g for g in sys_groups if staff_infos[g[0]].system_index == sys_cand[0]),
                                sys_groups[0],
                            )
                            sys_evs_tr = sys_cand[5]
                            for s_k in grp_tr:
                                st_k = staves[s_k]
                                d_v = (
                                    0.0
                                    if st_k.y_top <= tcy <= st_k.y_bot
                                    else min(abs(tcy - st_k.y_top), abs(tcy - st_k.y_bot))
                                )
                                st_real_evs = [
                                    ev_s for ev_s in sys_evs_tr
                                    if ev_s.staff_index == s_k and not ev_s.is_rest
                                ]
                                near_ev = (
                                    min(st_real_evs, key=lambda e: abs(e.x_norm - tcx_n))
                                    if st_real_evs else None
                                )
                                has_near = (near_ev is not None) and (abs(near_ev.x_norm - tcx_n) <= snap_tol_n)
                                cand_key = (0 if has_near else 1, d_v)
                                if cand_key < best_key:
                                    best_key = cand_key
                                    best_sys_tr = sys_cand
                                    best_st_i = s_k
                                    best_snapped_b = near_ev.beat_offset if has_near else None

                        if best_sys_tr is not None:
                            b0_tr = best_snapped_b if best_snapped_b is not None else x_to_beat(tcx, best_sys_tr, snap_note=True)
                            b1_tr = x_to_beat(tx1, best_sys_tr, snap_note=False) if (tx1 - tx0) >= sp0 * 3.5 else 0.0
                            if b0_tr is not None:
                                directives.append(
                                    ExpressionDirective(
                                        kind="trill",
                                        beat_start=b0_tr,
                                        beat_end=b1_tr if (b1_tr is not None and b1_tr > b0_tr + 0.15) else 0.0,
                                        label="tr",
                                        staff_index=best_st_i,
                                    )
                                )

                # 將相鄰極近之短 Span（如拆開的 'p'+'p' 或 'cresc'+'.'）合併後一併解析
                merged_spans: List[Tuple[str, float, float, float, float]] = []
                for span in spans:
                    chars = span.get("chars", [])
                    txt = "".join(c.get("c", "") for c in chars).strip()
                    bbox = span.get("bbox")
                    if not txt or not bbox:
                        continue
                    bx0, by0, bx1, by1 = [float(v) for v in bbox]
                    if (
                        merged_spans
                        and abs(0.5 * (by0 + by1) - 0.5 * (merged_spans[-1][2] + merged_spans[-1][4])) <= sp0 * 0.9
                        and 0.0 <= (bx0 - merged_spans[-1][3]) <= sp0 * 1.1
                        and len(merged_spans[-1][0]) <= 8
                        and len(txt) <= 8
                    ):
                        prev_t, px0, py0, px1, py1 = merged_spans[-1]
                        merged_spans[-1] = (prev_t + txt, min(px0, bx0), min(py0, by0), max(px1, bx1), max(py1, by1))
                    else:
                        merged_spans.append((txt, bx0, by0, bx1, by1))

                for txt, bx0, by0, bx1, by1 in merged_spans:
                    cy = 0.5 * (by0 + by1)

                    # 速度標記偵測（優先數字 ♩ = 116，次選首頁譜頭上方義大利速度術語如 Adagio sostenuto）
                    if numeric_bpm is None:
                        m_num = re.search(r"=\s*(\d{2,3})\b", txt)
                        if m_num:
                            v_b = int(m_num.group(1))
                            if 28 <= v_b <= 260:
                                numeric_bpm = v_b
                    if is_first_page and word_bpm is None and (top_sys_y - sp0 * 10.0) <= cy <= (top_sys_y + sp0 * 2.0):
                        wb = parse_tempo_marking(txt)
                        if wb:
                            word_bpm = wb

                    # 表情、強弱與速度變化文字偵測（支援複合寫法如 'p rit.' / 'pp rit.' / 'accel.' / 'a tempo' / 'più mosso' / 'pizz.' / 'con sord.'）
                    sys_hit = match_system(cy)
                    if sys_hit is None:
                        continue
                    if bx0 < sys_hit[3] - sp0 * 0.5:
                        continue
                    grp_hit = next(
                        (g for g in sys_groups if staff_infos[g[0]].system_index == sys_hit[0]),
                        sys_groups[0],
                    )
                    near_st_idx = min(
                        grp_hit,
                        key=lambda s_k: (
                            0.0 if staves[s_k].y_top <= cy <= staves[s_k].y_bot
                            else min(abs(cy - staves[s_k].y_top), abs(cy - staves[s_k].y_bot))
                        ),
                    )
                    parsed_list = parse_all_expressions_from_text(txt)
                    if parsed_list:
                        for kind, lbl, val in parsed_list:
                            b_pos = x_to_beat(bx0, sys_hit, snap_note=(kind in ("level", "accent")))
                            if b_pos is not None:
                                d_st = near_st_idx if kind in ("pizz", "arco", "mute", "unmute", "tech") else -1
                                directives.append(
                                    ExpressionDirective(kind=kind, beat_start=b_pos, label=lbl, value=val, staff_index=d_st)
                                )

                    # 結構導航文字偵測（D.C. / D.S. / al Fine / To Coda / Fine / Coda / Segno）
                    t_nav = txt.strip()
                    if len(t_nav) <= 28 and sys_hit[4]:
                        tl_nav = t_nav.lower()
                        nav_j_code = ""
                        nav_m_code = ""
                        if re.match(r"^(?:d\.?\s*c\.?|da\s+capo|d\.?\s*s\.?|dal\s+segno)\b", tl_nav):
                            nav_j_code, _ = _classify_nav_jump("", "", "", t_nav)
                        elif re.match(r"^fine\.?$", tl_nav):
                            nav_m_code = "fine"
                        elif re.match(r"^(?:to\s+coda|al\s+coda)\b", tl_nav):
                            nav_m_code = "tocoda"
                        elif re.match(r"^coda\.?$", tl_nav):
                            nav_m_code = "coda"
                        elif re.match(r"^segno\.?$", tl_nav):
                            nav_m_code = "segno"
                        if nav_j_code or nav_m_code:
                            cx_n = (0.5 * (bx0 + bx1)) / max(1.0, pw)
                            # D.C. / D.S. / Fine / To Coda 常對齊小節右端，Coda / Segno 對齊小節左端
                            ref_xn = (bx1 / max(1.0, pw)) if (nav_j_code or nav_m_code in ("fine", "tocoda")) else (bx0 / max(1.0, pw))
                            best_mi = min(
                                range(len(sys_hit[4])),
                                key=lambda mi: (
                                    0.0
                                    if sys_hit[4][mi].x_start_norm - 0.01 <= cx_n <= sys_hit[4][mi].x_end_norm + 0.01
                                    else min(abs(ref_xn - sys_hit[4][mi].x_start_norm), abs(ref_xn - sys_hit[4][mi].x_end_norm))
                                ),
                            )
                            for s_k in grp_hit:
                                if best_mi < len(staff_infos[s_k].measures):
                                    mo_k = staff_infos[s_k].measures[best_mi]
                                    if nav_j_code:
                                        mo_k.nav_jump = nav_j_code
                                        mo_k.nav_label = t_nav
                                    if nav_m_code:
                                        old_mks = [x for x in (mo_k.nav_marker or "").split(",") if x]
                                        if nav_m_code not in old_mks:
                                            old_mks.append(nav_m_code)
                                            mo_k.nav_marker = ",".join(old_mks)
                                        if not mo_k.nav_label:
                                            mo_k.nav_label = t_nav
                    # 曲中換速標示（僅限系統頂部上方，排除聲樂歌詞誤觸，例如 [4] Frischka / Allegro / Presto / Lento / ♩ = 140）
                    if cy <= sys_hit[1] + sp0 * 0.8:
                        mid_bpm = parse_tempo_marking(txt)
                        if mid_bpm is None:
                            m_mid = re.search(r"=\s*(\d{2,3})\b", txt)
                            if m_mid:
                                vb_m = int(m_mid.group(1))
                                if 28 <= vb_m <= 260:
                                    mid_bpm = vb_m
                        if mid_bpm is not None:
                            b_pos = x_to_beat(bx0, sys_hit, snap_note=False)
                            if b_pos is not None and b_pos > 0.8:
                                directives.append(
                                    ExpressionDirective(
                                        kind="tempo_abs",
                                        beat_start=b_pos,
                                        label=txt.strip()[:18],
                                        value=float(mid_bpm),
                                    )
                                )

                # 若整行包含跨 Span 雙詞速度術語（如 'a' + 'tempo' 或 '4' + 'Frischka' 未被單一 Span 捕獲），一併補強
                if line_vis_txt and line_bbox and len(line_vis_txt) <= 32:
                    lx0_l, ly0_l, lx1_l, ly1_l = [float(v) for v in line_bbox]
                    lcy_l = 0.5 * (ly0_l + ly1_l)
                    sys_hit_l = match_system(lcy_l)
                    if sys_hit_l is not None and lx0_l >= sys_hit_l[3] - sp0 * 0.5:
                        b_pos_l = x_to_beat(lx0_l, sys_hit_l, snap_note=False)
                        if b_pos_l is not None:
                            for kind_l, lbl_l, val_l in parse_all_expressions_from_text(line_vis_txt):
                                if kind_l in ("a_tempo", "accel", "rit", "tempo_rel"):
                                    if not any(d.kind == kind_l and abs(d.beat_start - b_pos_l) <= 0.35 for d in directives):
                                        directives.append(ExpressionDirective(kind=kind_l, beat_start=b_pos_l, label=lbl_l, value=val_l))
                            if b_pos_l > 0.8 and lcy_l <= sys_hit_l[1] + sp0 * 0.8:
                                wb_mid = parse_tempo_marking(line_vis_txt)
                                if wb_mid is not None and not any(d.kind == "tempo_abs" and abs(d.beat_start - b_pos_l) <= 0.5 for d in directives):
                                    directives.append(
                                        ExpressionDirective(
                                            kind="tempo_abs",
                                            beat_start=b_pos_l,
                                            label=line_vis_txt.strip()[:18],
                                            value=float(wb_mid),
                                        )
                                    )

        if inst_candidates:
            inst_candidates.sort(key=lambda it: it[0])
            detected_inst_lbl, detected_inst_imb = inst_candidates[0][1], inst_candidates[0][2]

        detected_bpm = numeric_bpm or word_bpm

        # 2. 解析延長記號 (Fermata 𝄐/𝄑)、波音／迴音／琶音／弓法／泛音／左手撥弦／單音震音與導航字元 (Segno / Coda)
        seen_fermata_beats: List[float] = []
        note_mark_glyph_map = [
            (_STACCATO_GLYPHS, "跳音 (Staccato)"),
            (_TENUTO_GLYPHS, "保持音 (Tenuto)"),
            (_UPPER_MORDENT_GLYPHS, "波音 (Prall)"),
            (_LOWER_MORDENT_GLYPHS, "下波音 (Mordent)"),
            (_TURN_GLYPHS, "迴音 (Turn)"),
            (_INV_TURN_GLYPHS, "逆迴音 (Inv.Turn)"),
            (_ARPEGGIO_GLYPHS, "琶音 (Arpeggio)"),
            (_DOWNBOW_GLYPHS, "下弓 (Down-bow)"),
            (_UPBOW_GLYPHS, "上弓 (Up-bow)"),
            (_HARMONIC_GLYPHS, "泛音 (Harmonic)"),
            (_LH_PIZZ_GLYPHS, "撥弦 (Pizzicato),左手撥弦 (+)"),
        ]
        all_note_mark_codes = set().union(*(s for s, _ in note_mark_glyph_map))
        for g in glyphs:
            if g.code in _FERMATAS:
                sys_hit = match_system(g.y)
                if sys_hit is not None:
                    b_pos = x_to_beat(g.x, sys_hit, snap_note=True)
                    if b_pos is not None and all(abs(b_pos - sb) > 0.15 for sb in seen_fermata_beats):
                        seen_fermata_beats.append(b_pos)
                        directives.append(ExpressionDirective(kind="fermata", beat_start=b_pos, label="𝄐"))
            elif g.code in _ACCENT_GLYPHS:
                sys_hit = match_system(g.y)
                if sys_hit is not None:
                    b_pos = x_to_beat(g.x, sys_hit, snap_note=True)
                    if b_pos is not None:
                        directives.append(ExpressionDirective(kind="accent", beat_start=b_pos, label=">"))
            elif g.code in (_SEGNO_GLYPHS | _CODA_GLYPHS):
                sys_hit = match_system(g.y)
                if sys_hit is not None and sys_hit[4]:
                    grp_hit = next(
                        (grp_c for grp_c in sys_groups if staff_infos[grp_c[0]].system_index == sys_hit[0]),
                        sys_groups[0],
                    )
                    gx_n = g.x / max(1.0, pw)
                    best_mi = min(
                        range(len(sys_hit[4])),
                        key=lambda mi: min(
                            abs(gx_n - sys_hit[4][mi].x_start_norm),
                            abs(gx_n - 0.5 * (sys_hit[4][mi].x_start_norm + sys_hit[4][mi].x_end_norm)),
                        ),
                    )
                    mk_code = "segno" if g.code in _SEGNO_GLYPHS else "coda"
                    # 若同一系統前方已有 Coda 跳點，較靠右的第一個 Coda 符號可能為 To Coda，最後一個為目標 Coda；預設標入 nav_marker
                    for s_k in grp_hit:
                        if best_mi < len(staff_infos[s_k].measures):
                            mo_k = staff_infos[s_k].measures[best_mi]
                            old_mks = [x for x in (mo_k.nav_marker or "").split(",") if x]
                            if mk_code not in old_mks:
                                old_mks.append(mk_code)
                                mo_k.nav_marker = ",".join(old_mks)
            elif g.code in _TREMOLO_HEAVY_GLYPHS:
                target_st = cls._assign_glyph_to_staff(g, staves)
                if target_st is not None:
                    xn = g.x / max(1.0, pw)
                    st_evs = [
                        e for e in page_events
                        if e.staff_index == target_st and not e.is_rest and not e.is_grace
                    ]
                    if st_evs:
                        nearest = min(st_evs, key=lambda e: abs(e.x_norm - xn))
                        if abs(nearest.x_norm - xn) <= (staves[target_st].sp * 1.8) / max(1.0, pw) and nearest.midi_notes:
                            if not nearest.tremolo_alt_notes:
                                nearest.tremolo_alt_notes = list(nearest.midi_notes)
                            if "震音" not in (nearest.articulation or ""):
                                nearest.articulation = f"{nearest.articulation},震音 (Tremolo)" if nearest.articulation else "震音 (Tremolo)"
            elif g.code in all_note_mark_codes:
                target_st = cls._assign_glyph_to_staff(g, staves)
                if target_st is not None:
                    xn = g.x / max(1.0, pw)
                    st_evs = [
                        e for e in page_events
                        if e.staff_index == target_st and not e.is_rest and not e.is_grace
                    ]
                    if st_evs:
                        nearest = min(st_evs, key=lambda e: abs(e.x_norm - xn))
                        tol_sp = 2.4 if g.code in _ARPEGGIO_GLYPHS else 1.8
                        if abs(nearest.x_norm - xn) <= (staves[target_st].sp * tol_sp) / max(1.0, pw):
                            for code_set, art_tags in note_mark_glyph_map:
                                if g.code in code_set:
                                    for single_tag in art_tags.split(","):
                                        if single_tag not in (nearest.articulation or ""):
                                            nearest.articulation = (
                                                f"{nearest.articulation},{single_tag}" if nearest.articulation else single_tag
                                            )
                                    break

        # 3. 解析向量漸強 (<) 與漸弱 (>) 開口線 (Hairpin Wedges)
        stroked_lines: List[Tuple[float, float, float, float]] = []
        max_hp_open = max(18.0, sp0 * 3.8)
        for dr in page.get_drawings():
            if dr.get("fill") is not None:
                continue
            for it in dr.get("items", []):
                if it[0] != "l":
                    continue
                p1, p2 = it[1], it[2]
                if abs(p2.x - p1.x) < 12.0 or abs(p2.y - p1.y) > max_hp_open:
                    continue
                if p1.x <= p2.x:
                    stroked_lines.append((float(p1.x), float(p2.x), float(p1.y), float(p2.y)))
                else:
                    stroked_lines.append((float(p2.x), float(p1.x), float(p2.y), float(p1.y)))

        used_line_idx = set()
        for i_l in range(len(stroked_lines)):
            if i_l in used_line_idx:
                continue
            ax0, ax1, ay0, ay1 = stroked_lines[i_l]
            for j_l in range(i_l + 1, len(stroked_lines)):
                if j_l in used_line_idx:
                    continue
                bx0, bx1, by0, by1 = stroked_lines[j_l]
                if abs(ax0 - bx0) > 4.5 or abs(ax1 - bx1) > 4.5:
                    continue
                gap_l = abs(ay0 - by0)
                gap_r = abs(ay1 - by1)
                mid_y = 0.25 * (ay0 + ay1 + by0 + by1)
                hp_kind = None
                if gap_l <= 2.2 and 2.8 <= gap_r <= max_hp_open:
                    hp_kind = "cresc"
                elif gap_r <= 2.2 and 2.8 <= gap_l <= max_hp_open:
                    hp_kind = "dim"
                if hp_kind is not None:
                    used_line_idx.add(i_l)
                    used_line_idx.add(j_l)
                    sys_hit = match_system(mid_y)
                    if sys_hit is not None:
                        b0 = x_to_beat(min(ax0, bx0), sys_hit, snap_note=False)
                        b1 = x_to_beat(max(ax1, bx1), sys_hit, snap_note=False)
                        if b0 is not None and b1 is not None and b1 > b0 + 0.15:
                            directives.append(
                                ExpressionDirective(
                                    kind=hp_kind,
                                    beat_start=b0,
                                    beat_end=b1,
                                    label=("<" if hp_kind == "cresc" else ">"),
                                )
                            )
                    break

        return directives, detected_bpm, detected_inst_lbl, detected_inst_imb

    @staticmethod
    def _extract_left_staff_labels(page, staves: List[_VecStaff]) -> Dict[int, str]:
        """擷取每行五線譜左端譜頭外的樂器文字標籤（如 Violin / Viola / Cello / 小提琴 / 中提琴）"""
        labels: Dict[int, str] = {}
        if not staves:
            return labels
        try:
            d = page.get_text("dict")
        except Exception:
            return labels
        for blk in d.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for line in blk.get("lines", []):
                bbox = line.get("bbox")
                if not bbox:
                    continue
                lx0, ly0, lx1, ly1 = [float(v) for v in bbox]
                txt_parts = []
                for spn in line.get("spans", []):
                    t = (spn.get("text") or "").strip()
                    # 排除 SMuFL 音樂字型專用字元與純小節號數字
                    t_clean = "".join(ch for ch in t if ord(ch) < 0xE000 or ord(ch) > 0xF8FF).strip()
                    if t_clean:
                        txt_parts.append(t_clean)
                txt = " ".join(txt_parts).strip()
                if not txt or txt.isdigit() or len(txt) > 24:
                    continue
                cy = 0.5 * (ly0 + ly1)
                best_i = None
                best_dy = 1e9
                for i, st in enumerate(staves):
                    if lx1 > st.x_left + st.sp * 1.2 or lx0 < 0:
                        continue
                    mid_y = 0.5 * (st.y_top + st.y_bot)
                    dy = abs(cy - mid_y)
                    if dy <= st.sp * 3.2 and dy < best_dy:
                        best_dy = dy
                        best_i = i
                if best_i is not None:
                    if best_i not in labels:
                        labels[best_i] = txt
                    continue
                # 若標籤垂直置中於相鄰兩行之間（例如小提琴＋鋼琴奏鳴曲中置中於鋼琴左右手之間的 Piano / Pno.），自動同時歸屬為 RH 與 LH！
                for i in range(len(staves) - 1):
                    s0, s1 = staves[i], staves[i + 1]
                    if lx1 > min(s0.x_left, s1.x_left) + s0.sp * 1.2 or lx0 < 0:
                        continue
                    gap_pair = s1.y_top - s0.y_bot
                    if (
                        abs(s0.x_left - s1.x_left) <= s0.sp * 2.5
                        and s0.sp * 1.2 <= gap_pair <= s0.sp * 12.5
                        and (s0.y_bot - s0.sp * 0.6) <= cy <= (s1.y_top + s0.sp * 0.6)
                    ):
                        if i not in labels:
                            labels[i] = f"{txt} RH"
                        if (i + 1) not in labels:
                            labels[i + 1] = f"{txt} LH"
                        break
        return labels

    @classmethod
    def enrich_omr_from_pdf(cls, doc, analysis: Optional[ScoreAnalysis]) -> bool:
        """混合型 PDF 補強引擎：當 PDF 音符為掃描圖或向量曲線而退回影像 OMR 時，
        仍直接從 PyMuPDF 原生文字層與向量繪圖層精準擷取樂器標示、速度術語、強弱記號與 < / > 開口線！
        """
        if doc is None or analysis is None or not analysis.has_staves:
            return False

        added_expr = False
        inst_candidates: List[Tuple[int, str, str]] = []

        for page_idx in range(min(doc.page_count, len(analysis.pages))):
            page = doc[page_idx]
            page_res = analysis.pages[page_idx]
            if not page_res.staves:
                continue
            pw = max(1.0, float(page.rect.width))
            ph = max(1.0, float(page.rect.height))
            staves = page_res.staves
            top_st_y = staves[0].y_top_norm * ph
            sp0 = max(4.0, staves[0].spacing_norm * ph)

            def _nearest_staff(cy_px: float) -> Optional[StaffInfo]:
                yn = cy_px / ph
                best_st = None
                best_d = 1e9
                for st_o in staves:
                    if st_o.y_top_norm <= yn <= st_o.y_bot_norm:
                        d = 0.0
                    else:
                        d = min(abs(yn - st_o.y_top_norm), abs(yn - st_o.y_bot_norm))
                    if d <= max(0.12, st_o.spacing_norm * 8.5) and d < best_d:
                        best_d = d
                        best_st = st_o
                return best_st

            def _append_expr_dedup(st_idx: int, x0_n: float, x1_n: float, kind: str, lbl: str) -> None:
                nonlocal added_expr
                for ex in page_res.raw_expressions:
                    if ex[0] == st_idx and ex[3] == kind and abs(ex[1] - x0_n) <= 0.035:
                        return
                page_res.raw_expressions.append((st_idx, x0_n, x1_n, kind, lbl))
                added_expr = True

            # 1. 原生文字層擷取（樂器標示、數字／義大利速度術語、強弱與 cresc./dim.）
            try:
                raw = page.get_text("rawdict")
            except Exception:
                raw = {}

            for blk in raw.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for line in blk.get("lines", []):
                    spans = line.get("spans", [])
                    if not spans:
                        continue
                    l_bbox = line.get("bbox")
                    line_txt = " ".join(
                        "".join(c.get("c", "") for c in sp_o.get("chars", [])).strip()
                        for sp_o in spans
                    ).strip()
                    if not line_txt or not l_bbox:
                        continue
                    lx0, ly0, lx1, ly1 = [float(v) for v in l_bbox]
                    lcy = 0.5 * (ly0 + ly1)

                    if page_idx == 0 and lcy <= top_st_y + sp0 * 2.5 and len(line_txt) <= 42:
                        g_lbl, g_imb = guess_instrument_from_text(line_txt)
                        if g_imb and g_imb != "鋼琴":
                            prio = 0 if lx0 <= pw * 0.32 else 1
                            inst_candidates.append((prio, g_lbl or line_txt, g_imb))
                        if analysis.detected_bpm is None:
                            m_num = re.search(r"=\s*(\d{2,3})\b", line_txt)
                            if m_num:
                                v_b = int(m_num.group(1))
                                if 28 <= v_b <= 260:
                                    analysis.detected_bpm = v_b
                                    page_res.detected_bpm = v_b
                            else:
                                wb = parse_tempo_marking(line_txt)
                                if wb:
                                    analysis.detected_bpm = wb
                                    page_res.detected_bpm = wb

                    # 逐 Span 檢查強弱與表情文字（含 SMuFL / Maestro PUA）
                    for sp_o in spans:
                        s_txt = "".join(c.get("c", "") for c in sp_o.get("chars", [])).strip()
                        s_bbox = sp_o.get("bbox")
                        if not s_txt or not s_bbox:
                            continue
                        sx0, sy0, sx1, sy1 = [float(v) for v in s_bbox]
                        st_hit = _nearest_staff(0.5 * (sy0 + sy1))
                        if st_hit is None:
                            continue
                        if sx0 / pw < st_hit.x_left_norm - 0.01:
                            continue
                        for k_p, l_p, _ in parse_all_expressions_from_text(s_txt):
                            _append_expr_dedup(st_hit.staff_index, sx0 / pw, sx1 / pw, k_p, l_p)

            # 2. 向量繪圖層擷取 < / > 漸強漸弱開口線
            stroked_lines: List[Tuple[float, float, float, float]] = []
            max_hp_open = max(18.0, sp0 * 3.8)
            try:
                drawings = page.get_drawings()
            except Exception:
                drawings = []
            for dr in drawings:
                if dr.get("fill") is not None:
                    continue
                for it in dr.get("items", []):
                    if it[0] != "l":
                        continue
                    p1, p2 = it[1], it[2]
                    if abs(p2.x - p1.x) < 12.0 or abs(p2.y - p1.y) > max_hp_open:
                        continue
                    if p1.x <= p2.x:
                        stroked_lines.append((float(p1.x), float(p2.x), float(p1.y), float(p2.y)))
                    else:
                        stroked_lines.append((float(p2.x), float(p1.x), float(p2.y), float(p1.y)))
            used_l = set()
            for i_l in range(len(stroked_lines)):
                if i_l in used_l:
                    continue
                ax0, ax1, ay0, ay1 = stroked_lines[i_l]
                for j_l in range(i_l + 1, len(stroked_lines)):
                    if j_l in used_l:
                        continue
                    bx0, bx1, by0, by1 = stroked_lines[j_l]
                    if abs(ax0 - bx0) > 4.5 or abs(ax1 - bx1) > 4.5:
                        continue
                    gap_l = abs(ay0 - by0)
                    gap_r = abs(ay1 - by1)
                    hp_kind = "cresc" if (gap_l <= 2.2 and 2.8 <= gap_r <= max_hp_open) else (
                        "dim" if (gap_r <= 2.2 and 2.8 <= gap_l <= max_hp_open) else None
                    )
                    if hp_kind is not None:
                        used_l.add(i_l)
                        used_l.add(j_l)
                        st_hit = _nearest_staff(0.25 * (ay0 + ay1 + by0 + by1))
                        if st_hit is not None:
                            _append_expr_dedup(
                                st_hit.staff_index,
                                min(ax0, bx0) / pw,
                                max(ax1, bx1) / pw,
                                hp_kind,
                                "<" if hp_kind == "cresc" else ">",
                            )
                        break

        if inst_candidates and not analysis.is_grand_staff:
            inst_candidates.sort(key=lambda it: it[0])
            best_lbl, best_imb = inst_candidates[0][1], inst_candidates[0][2]
            analysis.detected_instrument_label = best_lbl
            analysis.detected_instrument_timbre = best_imb
            for p_o in analysis.pages:
                p_o.detected_instrument_label = best_lbl
                p_o.detected_instrument_timbre = best_imb
                for st_o in p_o.staves:
                    st_o.part_name = best_lbl
                    st_o.instrument_timbre = best_imb
                for ev_o in p_o.events:
                    ev_o.part_name = best_lbl
                    ev_o.instrument_timbre = best_imb

        unify_score_part_names(analysis)
        if added_expr:
            from src.core.score_analyzer import ScoreAnalyzer
            ScoreAnalyzer.rebuild_timeline(
                analysis,
                beats_per_measure=analysis.beats_per_measure,
                enable_repeats=analysis.enable_repeats,
            )
        return added_expr or bool(inst_candidates)

    @staticmethod
    def _build_emmentaler_maps(page) -> Dict[str, Dict[int, int]]:
        """解析 LilyPond Emmentaler 字型的 PDF /Encoding /Differences 表，
        將子集字元索引動態轉譯為標準 SMuFL 編碼，讓所有 Mutopia / LilyPond 向量 PDF 皆可 100% 精準解析！"""
        maps: Dict[str, Dict[int, int]] = {}
        doc = getattr(page, "parent", None)
        if doc is None:
            return maps
        try:
            fonts = page.get_fonts()
        except Exception:
            return maps

        for f_info in fonts:
            xref = int(f_info[0])
            raw_name = str(f_info[3] or "")
            if "emmentaler" not in raw_name.lower():
                continue
            # 去掉 PDF 子集前綴 (如 JDWFAH+Emmentaler-20 -> Emmentaler-20)
            base_name = raw_name.split("+", 1)[-1]
            try:
                f_obj = doc.xref_object(xref)
            except Exception:
                continue
            m_enc = re.search(r"/Encoding\s+(\d+)\s+0\s+R", f_obj)
            enc_src = ""
            if m_enc:
                try:
                    enc_src = doc.xref_object(int(m_enc.group(1)))
                except Exception:
                    enc_src = ""
            elif "/Differences" in f_obj:
                enc_src = f_obj

            m_diff = re.search(r"/Differences\s*\[(.*?)\]", enc_src, re.S)
            if not m_diff:
                continue

            tokens = re.findall(r"\d+|/[^\s\[\]/()<>]+", m_diff.group(1))
            cur_code = 0
            c_map: Dict[int, int] = {}
            for tok in tokens:
                if tok.startswith("/"):
                    g_name = tok[1:]
                    smufl_cp = _EMMENTALER_GLYPH_TO_SMUFL.get(g_name)
                    if smufl_cp is not None:
                        c_map[cur_code] = smufl_cp
                    cur_code += 1
                else:
                    try:
                        cur_code = int(tok)
                    except ValueError:
                        pass
            if c_map:
                maps[base_name] = c_map
                maps[raw_name] = c_map
        return maps

    @staticmethod
    def _extract_glyphs(page) -> List[_Glyph]:
        out: List[_Glyph] = []
        em_maps = PDFVectorAnalyzer._build_emmentaler_maps(page)
        raw = page.get_text("rawdict")
        for blk in raw.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for line in blk.get("lines", []):
                for span in line.get("spans", []):
                    font_name = str(span.get("font", ""))
                    font_base = font_name.split("+", 1)[-1]
                    em_cmap = em_maps.get(font_name) or em_maps.get(font_base)
                    is_legacy_music = (em_cmap is None) and any(k in font_name.lower() for k in _LEGACY_MUSIC_FONT_KEYS)
                    for ch in span.get("chars", []):
                        c_str = ch.get("c", "")
                        if not c_str:
                            continue
                        code = ord(c_str[0])
                        if em_cmap is not None:
                            mapped = em_cmap.get(code)
                            if mapped is None:
                                continue
                            code = mapped
                        elif is_legacy_music and 0x20 <= code <= 0xFF:
                            code += 0xF000
                        bbox = ch.get("bbox")
                        origin = ch.get("origin")
                        if not bbox:
                            continue
                        x0, y0, x1, y1 = [float(v) for v in bbox]
                        cx = 0.5 * (x0 + x1)
                        # 對音樂字型而言，origin[1] 精準對應字形基準線（即符頭正中心 y 座標！）
                        cy = float(origin[1]) if (origin and code >= 0xE000) else 0.5 * (y0 + y1)
                        out.append(_Glyph(code=code, x=cx, y=cy, x0=x0, y0=y0, x1=x1, y1=y1, font=font_name))
        return out

    @staticmethod
    def _extract_line_segments(page) -> Tuple[List[Tuple[float, float, float]], List[Tuple[float, float, float]]]:
        """從 PDF 向量繪圖指令擷取水平線段 (y, x0, x1) 與垂直線段 (x, y0, y1)，相容按小節分段繪製的五線譜"""
        h_segs: List[Tuple[float, float, float]] = []
        v_segs: List[Tuple[float, float, float]] = []
        for dr in page.get_drawings():
            for item in dr.get("items", []):
                kind = item[0]
                if kind == "l":
                    p1, p2 = item[1], item[2]
                    dx, dy = abs(p2.x - p1.x), abs(p2.y - p1.y)
                    if dy <= 1.2 and dx >= 15.0:
                        h_segs.append((0.5 * (p1.y + p2.y), min(p1.x, p2.x), max(p1.x, p2.x)))
                    elif dx <= 1.2 and dy >= 12.0:
                        v_segs.append((0.5 * (p1.x + p2.x), min(p1.y, p2.y), max(p1.y, p2.y)))
                elif kind == "re":
                    r = item[1]
                    rw, rh = abs(r.width), abs(r.height)
                    if rh <= 2.5 and rw >= 15.0:
                        h_segs.append((0.5 * (r.y0 + r.y1), r.x0, r.x1))
                    elif rw <= 2.5 and rh >= 12.0:
                        v_segs.append((0.5 * (r.x0 + r.x1), r.y0, r.y1))

        # 合併同 X 座標且首尾相接或重疊之分段垂直線段（MuseScore 4 等製譜軟體會將貫穿多行的小節線拆成逐行相接線段！）
        if v_segs:
            v_segs.sort(key=lambda s: (round(s[0] / 1.2), s[1]))
            x_buckets: List[List[Tuple[float, float, float]]] = []
            for seg in sorted(v_segs, key=lambda s: s[0]):
                if x_buckets and abs(seg[0] - x_buckets[-1][0][0]) <= 1.2:
                    x_buckets[-1].append(seg)
                else:
                    x_buckets.append([seg])
            merged_v: List[Tuple[float, float, float]] = []
            for bkt in x_buckets:
                bkt.sort(key=lambda s: s[1])
                cur_x_sum = bkt[0][0] * (bkt[0][2] - bkt[0][1])
                cur_len = max(1e-3, bkt[0][2] - bkt[0][1])
                cur_y0, cur_y1 = bkt[0][1], bkt[0][2]
                for vx, vy0, vy1 in bkt[1:]:
                    if vy0 <= cur_y1 + 1.5:
                        seg_l = max(1e-3, vy1 - vy0)
                        cur_x_sum += vx * seg_l
                        cur_len += seg_l
                        cur_y1 = max(cur_y1, vy1)
                    else:
                        merged_v.append((cur_x_sum / cur_len, cur_y0, cur_y1))
                        cur_len = max(1e-3, vy1 - vy0)
                        cur_x_sum = vx * cur_len
                        cur_y0, cur_y1 = vy0, vy1
                merged_v.append((cur_x_sum / cur_len, cur_y0, cur_y1))
            v_segs = merged_v

        return h_segs, v_segs

    @staticmethod
    def _group_staff_lines(
        h_segs: List[Tuple[float, float, float]],
        pw: float,
        ph: float,
    ) -> List[_VecStaff]:
        """先將同高度 y 的按小節分段水平線段串接還原成整行譜線，再以等距梳狀搜尋群組為 5 條五線譜"""
        if not h_segs:
            return []
        sorted_h = sorted(h_segs, key=lambda s: s[0])
        y_groups: List[List[Tuple[float, float, float]]] = []
        for seg in sorted_h:
            # 以 0.65pt 緊密聚合同一譜線，避免相鄰 1.2pt 的水平連槓或加線拉偏真實譜線 y 座標！
            if y_groups and abs(seg[0] - y_groups[-1][0][0]) <= 0.65:
                y_groups[-1].append(seg)
            else:
                y_groups.append([seg])

        merged_y: List[Tuple[float, float, float, float]] = []
        for grp in y_groups:
            # 合併同一 y 上的所有 [x0, x1] 區間，計算實際總覆蓋寬度（解決 MuseScore 逐小節畫譜線被 0.35*pw 濾掉的問題！）
            intervals = sorted((s[1], s[2]) for s in grp)
            union_iv: List[List[float]] = [[intervals[0][0], intervals[0][1]]]
            for ix0, ix1 in intervals[1:]:
                if ix0 <= union_iv[-1][1] + 3.0:
                    union_iv[-1][1] = max(union_iv[-1][1], ix1)
                else:
                    union_iv.append([ix0, ix1])
            total_cov = sum(iv[1] - iv[0] for iv in union_iv)
            xl_g = union_iv[0][0]
            xr_g = union_iv[-1][1]
            if total_cov >= pw * 0.16 and (xr_g - xl_g) >= pw * 0.18:
                lens = [max(1.0, s[2] - s[1]) for s in grp]
                avg_y = float(np.average([s[0] for s in grp], weights=lens))
                merged_y.append((avg_y, xl_g, xr_g, total_cov))

        staves: List[_VecStaff] = []
        used_idx = set()
        n_my = len(merged_y)
        for i in range(n_my):
            if i in used_idx:
                continue
            y0 = merged_y[i][0]
            found_comb = None
            for j in range(i + 1, min(n_my, i + 4)):
                if j in used_idx:
                    continue
                d1 = merged_y[j][0] - y0
                if d1 < 3.0:
                    continue
                if d1 > 18.0:
                    break
                idxs = [i, j]
                tol = max(1.0, d1 * 0.18)
                ok = True
                search_k = j + 1
                for step_k in range(2, 5):
                    exp_y = y0 + step_k * d1
                    hit_k = -1
                    best_dy = 1e9
                    for m_k in range(search_k, n_my):
                        if m_k in used_idx:
                            continue
                        dy_k = merged_y[m_k][0] - exp_y
                        if dy_k < -tol:
                            continue
                        if dy_k > tol:
                            break
                        if abs(dy_k) < best_dy:
                            best_dy = abs(dy_k)
                            hit_k = m_k
                    if hit_k < 0:
                        ok = False
                        break
                    idxs.append(hit_k)
                    search_k = hit_k + 1
                if ok:
                    ys = [merged_y[u][0] for u in idxs]
                    xls = [merged_y[u][1] for u in idxs]
                    xrs = [merged_y[u][2] for u in idxs]
                    covs = [merged_y[u][3] for u in idxs]
                    diffs = np.diff(ys)
                    med_sp = float(np.median(diffs))
                    # 同一組五線譜的 5 條譜線必須水平起訖一致，避免把上方 1 sp 處的單小節連槓或加線誤納為第 1 條譜線！
                    span_consistent = (
                        (max(xls) - min(xls)) <= max(18.0, pw * 0.06)
                        and (max(xrs) - min(xrs)) <= max(18.0, pw * 0.06)
                        and min(covs) >= max(covs) * 0.65
                    )
                    if (
                        span_consistent
                        and 3.0 <= med_sp <= 18.0
                        and np.all(np.abs(diffs - med_sp) <= max(1.0, med_sp * 0.18))
                    ):
                        found_comb = (idxs, ys, med_sp)
                        break
            if found_comb is not None:
                idxs, ys, med_sp = found_comb
                for u in idxs:
                    used_idx.add(u)
                xl = float(np.median([merged_y[u][1] for u in idxs]))
                xr = float(np.median([merged_y[u][2] for u in idxs]))
                staves.append(_VecStaff(y_lines=ys, x_left=xl, x_right=xr, sp=med_sp))
        return staves

    @staticmethod
    def _group_systems(
        staves: List[_VecStaff],
        v_segs: List[Tuple[float, float, float]],
    ) -> List[List[int]]:
        """將有跨行貫穿小節線或左端系統連線之相鄰五線譜合併為系統群組（支援 2 行鋼琴與 N 行多樂器重奏總譜）"""
        if not staves:
            return []
        groups: List[List[int]] = []
        i = 0
        while i < len(staves):
            grp = [i]
            while grp[-1] + 1 < len(staves):
                s_prev = staves[grp[-1]]
                s_next = staves[grp[-1] + 1]
                gap = s_next.y_top - s_prev.y_bot
                if not (
                    abs(s_prev.x_left - s_next.x_left) <= s_prev.sp * 2.5
                    and s_prev.sp * 1.2 <= gap <= s_prev.sp * 18.0
                ):
                    break
                # 檢查是否有垂直線（左端系統線或跨行小節線）連接 s_prev 與 s_next
                bridge_bars = [
                    vx for vx, vy0, vy1 in v_segs
                    if (s_prev.x_left - s_prev.sp * 2.0) <= vx <= (s_prev.x_right + s_prev.sp * 2.0)
                    and vy0 <= s_prev.y_top + s_prev.sp * 0.8
                    and vy1 >= s_next.y_bot - s_next.sp * 0.8
                ]
                if len(bridge_bars) >= 1:
                    grp.append(grp[-1] + 1)
                else:
                    break
            if len(grp) == 2:
                staves[grp[0]].paired_local_idx = grp[1]
                staves[grp[1]].paired_local_idx = grp[0]
            groups.append(grp)
            i = grp[-1] + 1
        return groups

    @staticmethod
    def _parse_staff_header(st: _VecStaff, glyphs: List[_Glyph], default_key_fifths: int):
        """辨識此行譜號 (高/低音)、調號升降記號數與拍號，並算出精準 header_end_x"""
        sp = st.sp
        hdr_max_x = st.x_left + sp * 20.0
        hdr_glyphs = [
            g for g in glyphs
            if (st.x_left - sp) <= g.x <= hdr_max_x
            and (st.y_top - sp * 1.6) <= g.y <= (st.y_bot + sp * 1.6)
        ]
        hdr_glyphs.sort(key=lambda g: g.x)

        clef_x1 = st.x_left + sp * 2.5
        for g in hdr_glyphs:
            if g.code in _TREBLE_CLEFS:
                st.clef = "treble"
                clef_x1 = max(clef_x1, g.x1)
                break
            if g.code in _BASS_CLEFS:
                st.clef = "bass"
                clef_x1 = max(clef_x1, g.x1)
                break
            if g.code in _C_CLEFS:
                # 依 C 譜號中心基準線判定中音譜號 (第 3 線 y_lines[2]) 或次中音譜號 (第 4 線 y_lines[1])
                st.clef = "tenor" if abs(g.y - st.y_lines[1]) < abs(g.y - st.y_lines[2]) - sp * 0.15 else "alto"
                clef_x1 = max(clef_x1, g.x1)
                break

        # 找到第一顆音符的 x 座標，調號與拍號必位於 [clef_x1, first_note_x]
        first_note_x = st.x_right
        for g in hdr_glyphs:
            if g.code in _ALL_NOTEHEADS and g.x > clef_x1 + sp * 0.5:
                first_note_x = g.x0
                break

        sharps_hdr = [g for g in hdr_glyphs if g.code in _SHARPS and clef_x1 - 2.0 <= g.x <= first_note_x - sp * 0.8]
        flats_hdr = [g for g in hdr_glyphs if g.code in _FLATS and clef_x1 - 2.0 <= g.x <= first_note_x - sp * 0.8]
        nats_hdr = [g for g in hdr_glyphs if g.code in _NATURALS and clef_x1 - 2.0 <= g.x <= first_note_x - sp * 0.8]

        # 過濾掉離譜號太遠（其實屬於第一個音符的臨時記號）
        def filter_key_cluster(items: List[_Glyph], ref_x: float) -> List[_Glyph]:
            if not items:
                return []
            items.sort(key=lambda g: g.x)
            # 若第一個記號距譜號（或前導還原調號）超過 4.5*sp，多半是首音的臨時記號而非調號
            if items[0].x - ref_x > sp * 4.5:
                return []
            cluster = [items[0]]
            for it in items[1:]:
                if it.x - cluster[-1].x <= sp * 2.2:
                    cluster.append(it)
                else:
                    break
            return cluster

        ks_nats = filter_key_cluster(nats_hdr, clef_x1) if default_key_fifths != 0 else []
        ks_ref_x = ks_nats[-1].x1 if ks_nats else clef_x1
        ks_sharps = filter_key_cluster([g for g in sharps_hdr if g.x >= ks_ref_x - 2.0], ks_ref_x)
        ks_flats = filter_key_cluster([g for g in flats_hdr if g.x >= ks_ref_x - 2.0], ks_ref_x)
        if ks_sharps and len(ks_sharps) >= len(ks_flats):
            st.key_fifths = min(7, len(ks_sharps))
            last_hdr_x = ks_sharps[-1].x1
        elif ks_flats:
            st.key_fifths = -min(7, len(ks_flats))
            last_hdr_x = ks_flats[-1].x1
        elif ks_nats and len(ks_nats) >= min(2, abs(default_key_fifths)):
            # 轉入無升降調 (C 大調 / A 小調)：由整組還原記號 ♮ 取消前調升降號
            st.key_fifths = 0
            last_hdr_x = ks_nats[-1].x1
        else:
            st.key_fifths = default_key_fifths
            last_hdr_x = clef_x1

        # 拍號偵測（C / ₵ / 數字拍號）
        ts_x0 = last_hdr_x - 1.0
        ts_x1 = min(first_note_x - sp * 0.3, last_hdr_x + sp * 5.0)
        ts_glyphs = [g for g in hdr_glyphs if ts_x0 <= g.x <= ts_x1]
        for g in ts_glyphs:
            if g.code in _CUT_TIME:
                st.time_sig = "2/2"
                last_hdr_x = max(last_hdr_x, g.x1)
            elif g.code in _COMMON_TIME:
                st.time_sig = "4/4"
                last_hdr_x = max(last_hdr_x, g.x1)
        if st.time_sig is None:
            digs = [g for g in ts_glyphs if g.code in _TS_DIGITS]
            if len(digs) >= 2:
                digs.sort(key=lambda g: g.y)
                num_d = _TS_DIGITS[digs[0].code]
                den_d = _TS_DIGITS[digs[-1].code]
                if den_d in (2, 4, 8) and 2 <= num_d <= 12:
                    st.time_sig = f"{num_d}/{den_d}"
                    last_hdr_x = max(last_hdr_x, max(d.x1 for d in digs))

        st.header_end_x = min(first_note_x - sp * 0.35, last_hdr_x + sp * 0.65)
        st.header_end_x = max(st.header_end_x, clef_x1 + sp * 0.5)

    @staticmethod
    def _detect_time_sig_in_xrange(
        st: _VecStaff,
        glyphs: List[_Glyph],
        x0: float,
        x1: float,
    ) -> Optional[str]:
        """偵測五線譜中段 [x0, x1] 區間內是否出現新的拍號字元（支援 2/4, 3/4, 4/4, 6/8, C, ₵ 等曲中換拍號）。"""
        if x1 <= x0 + 1.0:
            return None
        sp = st.sp
        ts_glyphs = [
            g for g in glyphs
            if (x0 <= g.x <= x1)
            and ((st.y_top - sp * 1.2) <= g.y <= (st.y_bot + sp * 1.2))
            and (g.code in _CUT_TIME or g.code in _COMMON_TIME or g.code in _TS_DIGITS)
        ]
        if not ts_glyphs:
            return None
        for g in ts_glyphs:
            if g.code in _CUT_TIME:
                return "2/2"
            if g.code in _COMMON_TIME:
                return "4/4"
        digs = [g for g in ts_glyphs if g.code in _TS_DIGITS]
        if len(digs) >= 2:
            digs.sort(key=lambda g: g.y)
            num_d = _TS_DIGITS[digs[0].code]
            den_d = _TS_DIGITS[digs[-1].code]
            if den_d in (2, 4, 8) and 2 <= num_d <= 12:
                return f"{num_d}/{den_d}"
        return None

    @staticmethod
    def _find_staff_barlines(
        st: _VecStaff,
        v_segs: List[Tuple[float, float, float]],
        sys_top: Optional[float] = None,
        sys_bot: Optional[float] = None,
        is_multi_staff: bool = False,
        noteheads: Optional[List[_Glyph]] = None,
        sys_staves: Optional[List[_VecStaff]] = None,
    ):
        """嚴格辨識小節線：
        1. 多行系統優先採用貫穿全系統的小節線 (`sys_bars`)，徹底排除單行內的 E4/F5 符幹
        2. 若為分群斷開式小節線（如獨奏小提琴＋鋼琴大譜表、管弦樂分組總譜），亦支援跨多行子群組小節線（如鋼琴雙手連貫小節線）與排除符頭相鄰符幹之單行小節線
        """
        sp = st.sp
        sys_xs: List[float] = []
        subgroup_xs: List[float] = []
        staff_xs: List[float] = []
        s_top = st.y_top if sys_top is None else sys_top
        s_bot = st.y_bot if sys_bot is None else sys_bot
        local_heads = [
            g for g in (noteheads or [])
            if (st.y_top - sp * 5.0) <= g.y <= (st.y_bot + sp * 5.0)
        ]
        sys_tops = [ss.y_top for ss in (sys_staves or [])]
        sys_bots = [ss.y_bot for ss in (sys_staves or [])]

        for vx, vy0, vy1 in v_segs:
            if not ((st.header_end_x + sp * 1.5) <= vx <= (st.x_right + sp * 0.8)):
                continue
            is_sys_bar = (
                is_multi_staff
                and abs(vy0 - s_top) <= sp * 0.65
                and abs(vy1 - s_bot) <= sp * 0.65
            )
            if is_sys_bar:
                sys_xs.append(vx)
                continue

            # 跨多行子群組小節線（例如獨奏＋鋼琴譜中貫穿鋼琴 RH+LH 兩行、但與上方小提琴斷開的小節線）
            if (
                is_multi_staff
                and sys_tops
                and vy0 <= st.y_top + sp * 0.25
                and vy1 >= st.y_bot - sp * 0.25
                and (vy1 - vy0) >= (st.y_bot - st.y_top) + sp * 2.5
                and any(abs(vy0 - ty) <= sp * 0.45 for ty in sys_tops)
                and any(abs(vy1 - by) <= sp * 0.45 for by in sys_bots)
            ):
                subgroup_xs.append(vx)
                continue

            is_exact_staff_bar = (
                abs(vy0 - st.y_top) <= sp * 0.20
                and abs(vy1 - st.y_bot) <= sp * 0.20
            )
            if is_exact_staff_bar:
                # 若此垂直線緊貼本行任一符頭左右側（即符幹，例如底線 E4 向上符幹或頂線 F5 向下符幹），絕非小節線！
                touches_notehead = any(
                    (g.x0 - sp * 0.30) <= vx <= (g.x1 + sp * 0.30)
                    for g in local_heads
                )
                if not touches_notehead:
                    staff_xs.append(vx)

        # 多行系統若已有貫穿全系統之「內部」小節線，只採用系統小節線，杜絕單行符幹混入；
        # 若僅行尾有全系統線而內部為分群斷開式小節線（如小提琴＋鋼琴），合併子群組線與單行小節線再由 _align_system_barlines 跨行共識！
        has_interior_sys_bars = any(vx < st.x_right - sp * 2.0 for vx in sys_xs)
        xs = sys_xs if (is_multi_staff and has_interior_sys_bars) else (sys_xs + subgroup_xs + staff_xs)
        xs.sort()
        dedup: List[float] = []
        for x in xs:
            if not dedup or (x - dedup[-1]) >= sp * 2.0:
                dedup.append(x)
        st.barlines_x = dedup

    @staticmethod
    def _align_system_barlines(staves: List[_VecStaff], sys_groups: List[List[int]]):
        for grp in sys_groups:
            if len(grp) < 2:
                continue
            sp0 = staves[grp[0]].sp
            # 統計同系統內各行在相同 X 位置出現小節線的次數，至少需 >= 2 行共識才視為系統小節線
            all_pts = sorted((bx, idx) for idx in grp for bx in staves[idx].barlines_x)
            clusters: List[List[Tuple[float, int]]] = []
            for bx, idx in all_pts:
                if clusters and (bx - clusters[-1][-1][0]) < sp0 * 2.5:
                    clusters[-1].append((bx, idx))
                else:
                    clusters.append([(bx, idx)])
            min_votes = min(2, len(grp))
            merged = [
                float(np.mean([pt[0] for pt in cl]))
                for cl in clusters
                if len({pt[1] for pt in cl}) >= min_votes
            ]
            for idx in grp:
                staves[idx].barlines_x = list(merged)

    @staticmethod
    def _measure_edges(st: _VecStaff) -> List[float]:
        edges = [st.header_end_x] + [bx for bx in st.barlines_x if bx > st.header_end_x + st.sp * 2.0]
        if not edges or (st.x_right - edges[-1]) > st.sp * 3.0:
            edges.append(st.x_right)
        return edges

    @staticmethod
    def _assign_glyph_to_staff(g: _Glyph, staves: List[_VecStaff]) -> Optional[int]:
        best_i = None
        best_d = 1e9
        for i, st in enumerate(staves):
            if g.x < st.header_end_x - st.sp * 0.4 or g.x > st.x_right + st.sp * 1.2:
                continue
            mid_y = 0.5 * (st.y_top + st.y_bot)
            d = abs(g.y - mid_y)
            if d <= st.sp * 7.5 and d < best_d:
                best_d = d
                best_i = i
        return best_i

    @classmethod
    def _detect_measure_repeats(
        cls,
        staves: List[_VecStaff],
        staff_glyphs: List[List[_Glyph]],
        grp: List[int],
        mx1: float,
        mx2: float,
        is_first_in_sys: bool = False,
    ) -> Tuple[bool, bool]:
        """通用向量 PDF 反覆記號偵測（同時支援 SMuFL 0xE040..0xE044、MuseScore、LilyPond Emmentaler 雙點與 Finale）：
        - 偵測左小節線 (mx1) 右側之反覆起點 ||: (repeat_start)
        - 偵測右小節線 (mx2) 左側之反覆終點 :|| (repeat_end)
        """
        rep_start = False
        rep_end = False
        for s_i in grp:
            st = staves[s_i]
            sp = max(2.0, st.sp)
            gl_list = staff_glyphs[s_i]
            left_lo = mx1 - sp * (1.8 if is_first_in_sys else 0.45)
            left_hi = mx1 + sp * 2.6
            right_lo = mx2 - sp * 2.6
            right_hi = mx2 + sp * 0.45

            # 1. 專用 SMuFL 反覆符號與專用反覆點 (0xE040..0xE044)
            ded_xs: List[float] = []
            for g in gl_list:
                if g.code in _REPEAT_COMBINED_DOTS or g.code in _REPEAT_SINGLE_DOT_DEDICATED:
                    if not (st.y_top - sp * 0.6 <= g.y <= st.y_bot + sp * 0.6):
                        continue
                    if g.code == 0xE040 and left_lo <= g.x <= left_hi:
                        rep_start = True
                    elif g.code == 0xE041 and right_lo <= g.x <= right_hi:
                        rep_end = True
                    elif g.code == 0xE042:
                        if left_lo <= g.x <= left_hi:
                            rep_start = True
                        if right_lo <= g.x <= right_hi:
                            rep_end = True
                    else:
                        ded_xs.append(g.x)

            # 2. 通用雙圓點偵測（支援 LilyPond Emmentaler `dots.dot` 0xE1E7 與舊版字型：位於第 2、3 間且垂直對齊之雙點，排除符頭附點）
            aug_cands = [
                g for g in gl_list
                if g.code in _AUG_DOTS
                and (st.y_top + sp * 0.75 <= g.y <= st.y_bot - sp * 0.75)
                and ((left_lo <= g.x <= left_hi) or (right_lo <= g.x <= right_hi))
            ]
            pair_xs: List[float] = []
            if len(aug_cands) >= 2:
                heads_near = [
                    h for h in gl_list
                    if h.code in _ALL_NOTEHEADS and (mx1 - sp * 2.0 <= h.x <= mx2 + sp * 2.0)
                ]
                for i_a in range(len(aug_cands)):
                    for j_a in range(i_a + 1, len(aug_cands)):
                        g1, g2 = aug_cands[i_a], aug_cands[j_a]
                        if abs(g1.x - g2.x) <= sp * 0.48 and (sp * 0.55 <= abs(g1.y - g2.y) <= sp * 1.55):
                            dx_m = 0.5 * (g1.x + g2.x)
                            # 排除緊貼在符頭右側的雙音和弦附點
                            is_note_dot = any(
                                (sp * 0.15 <= (dx_m - h.x) <= sp * 1.65)
                                and (min(g1.y, g2.y) - sp * 0.6 <= h.y <= max(g1.y, g2.y) + sp * 0.6)
                                for h in heads_near
                            )
                            if not is_note_dot:
                                pair_xs.append(dx_m)

            for dx_v in (ded_xs + pair_xs):
                if left_lo <= dx_v <= left_hi:
                    rep_start = True
                if right_lo <= dx_v <= right_hi:
                    rep_end = True

        return rep_start, rep_end

    @staticmethod
    def _extract_volta_markers(page) -> List[Tuple[float, float, int]]:
        """擷取頁面上之反覆結尾標記（1. / 2.），回傳 [(cx, cy, ending_num), ...]。"""
        markers: List[Tuple[float, float, int]] = []
        try:
            blocks = page.get_text("dict").get("blocks", [])
        except Exception:
            return markers
        for b in blocks:
            for ln in b.get("lines", []):
                for sp in ln.get("spans", []):
                    t = str(sp.get("text", "")).strip()
                    m = re.fullmatch(r"([12])\.", t)
                    if not m:
                        continue
                    bb = sp.get("bbox")
                    if not bb or len(bb) < 4:
                        continue
                    cx = 0.5 * (float(bb[0]) + float(bb[2]))
                    cy = 0.5 * (float(bb[1]) + float(bb[3]))
                    markers.append((cx, cy, int(m.group(1))))
        return markers

    @staticmethod
    def _detect_measure_volta(
        staves: List[_VecStaff],
        grp: List[int],
        mx1: float,
        mx2: float,
        volta_markers: List[Tuple[float, float, int]],
    ) -> int:
        """判斷目前系統小節 [mx1, mx2] 上方是否標示第一結尾 (1.) 或第二結尾 (2.)。"""
        if not volta_markers or not grp:
            return 0
        top_i = grp[0]
        st0 = staves[top_i]
        sp = max(2.0, st0.sp)
        prev_bot = staves[top_i - 1].y_bot if top_i > 0 else 0.0
        y_lo = max(prev_bot + sp * 0.4, st0.y_top - sp * 6.5)
        y_hi = st0.y_top - sp * 0.1
        x_lo = mx1 - sp * 0.9
        x_hi = min(mx2 - sp * 0.15, mx1 + max(sp * 3.2, (mx2 - mx1) * 0.65))
        for vx, vy, vnum in volta_markers:
            if y_lo <= vy <= y_hi and x_lo <= vx <= x_hi:
                return vnum
        return 0

    @classmethod
    def _estimate_pickup_measure_beats(
        cls,
        staves: List[_VecStaff],
        staff_glyphs: List[List[_Glyph]],
        grp: List[int],
        mx1: float,
        mx2: float,
        edges_x: List[float],
        carry_beats: float,
    ) -> float:
        """通用弱起小節（Anacrusis / Pickup Measure）真實拍數偵測：
        當第一小節寬度顯著窄於同行後續標準小節，且內部僅含不完整拍值（如單顆四分音符、八分音符或二分音符）時，
        回傳其真實弱起拍數而非硬拉成整小節拍數（例如 4/4 拍中 1 拍弱起回傳 1.0 拍）。
        """
        other_mws = [edges_x[k + 1] - edges_x[k] for k in range(1, len(edges_x) - 1) if edges_x[k + 1] > edges_x[k]]
        if not other_mws:
            return carry_beats
        mw = mx2 - mx1
        med_mw = float(np.median(other_mws))
        if med_mw <= 1e-3 or mw >= med_mw * 0.68:
            return carry_beats

        sp0 = staves[grp[0]].sp
        all_heads: List[_Glyph] = []
        all_dots: List[_Glyph] = []
        all_flags: List[_Glyph] = []
        resting_staff_sums: List[float] = []
        has_whole = False
        has_half = False

        for s_i in grp:
            gl_list = staff_glyphs[s_i]
            heads_i = [g for g in gl_list if g.code in _ALL_NOTEHEADS and (mx1 - 2.0) <= g.x <= (mx2 + 2.0)]
            dots_i = [g for g in gl_list if g.code in _AUG_DOTS and mx1 <= g.x <= mx2 + sp0]
            flags_i = [g for g in gl_list if g.code in (_FLAG_EIGHTH | _FLAG_16TH) and (mx1 - 2.0) <= g.x <= (mx2 + sp0 * 1.5)]
            rests_i = [g for g in gl_list if g.code in _NON_WHOLE_RESTS and (mx1 - 1.5) <= g.x <= (mx2 + 1.5)]
            if any(g.code in _NOTEHEAD_WHOLE for g in heads_i):
                has_whole = True
            if any(g.code in _NOTEHEAD_HALF for g in heads_i):
                has_half = True
            all_heads.extend(heads_i)
            all_dots.extend(dots_i)
            all_flags.extend(flags_i)
            if not heads_i and rests_i:
                r_sum = sum(cls._rest_glyph_beats(r.code) for r in rests_i)
                if 0.25 <= r_sum <= carry_beats - 0.25:
                    resting_staff_sums.append(r_sum)

        if has_whole or not all_heads:
            return carry_beats

        # 優先級 1：若同系統休止中的聲部帶有明確非全休止符（如左手四分休止符 = 1.0 拍），直接作為最精準的弱起拍數！
        if resting_staff_sums:
            return float(min(resting_staff_sums))

        # 群組所有音符水平欄位數量 K
        xs_sorted = sorted(g.x for g in all_heads)
        k_cols = 0
        last_x = -1e9
        for xv in xs_sorted:
            if xv - last_x > sp0 * 0.78:
                k_cols += 1
                last_x = xv

        # 優先級 2：單一拍點弱起（K == 1）
        if k_cols == 1:
            has_dot = bool(all_dots)
            if has_half:
                dur = 3.0 if has_dot else 2.0
            elif any(g.code in _FLAG_16TH for g in all_flags):
                dur = 0.375 if has_dot else 0.25
            elif any(g.code in _FLAG_EIGHTH for g in all_flags):
                dur = 0.75 if has_dot else 0.5
            else:
                dur = 1.5 if has_dot else 1.0
            if 0.25 <= dur <= carry_beats - 0.25:
                return dur

        # 優先級 3：多音短弱起（如兩個八分音符 = 1.0 拍、三個八分音符 = 1.5 拍），依小節寬度比例吸附至 0.5 拍網格
        if 2 <= k_cols <= 4 and mw < med_mw * 0.58:
            est = round((carry_beats * (mw / med_mw)) * 2.0) / 2.0
            est = max(0.5, min(carry_beats - 0.5, est))
            if est < carry_beats - 0.25:
                return est

        return carry_beats

    @staticmethod
    def _rest_glyph_beats(code: int) -> float:
        if code in _REST_WHOLE:
            return 4.0
        if code in _REST_HALF:
            return 2.0
        if code in _REST_QUARTER:
            return 1.0
        if code in _REST_EIGHTH:
            return 0.5
        if code in _REST_16TH:
            return 0.25
        return 0.0

    @classmethod
    def _solve_system_column_beats(
        cls,
        col_xs: List[float],
        col_has_acc: List[bool],
        col_has_dot: List[bool],
        mx1: float,
        mx2: float,
        sp: float,
        beats_per_measure: float,
        start_beat: float = 0.0,
        col_locked_durs: Optional[List[Optional[float]]] = None,
    ) -> List[float]:
        """在整個 System 共用的水平時間軸上為 K 個垂直對齊音符欄位分配精準起拍點：
        - 解決跨行三連音與某手休止時（如月光奏鳴曲 M5, M8, M9, M10, M23）雙手錯位搶拍問題
        - 自動校正臨時記號 (♯/♭/♮) 推寬間距造成的節奏扭曲（僅對因臨時記號拉寬的間距扣回，絕不壓縮正常間距！）
        - 若部分欄位具明確已知時值（例如獨奏／雙手齊奏二分音符 2.0 拍、附點四分 1.5 拍），鎖定其拍長並於剩餘拍數求解其餘欄位
        """
        K = len(col_xs)
        if K == 0:
            return []
        rem_beats = max(0.25, beats_per_measure - start_beat)
        if K == 1:
            return [start_beat]

        raw_dxs = [col_xs[i + 1] - col_xs[i] for i in range(K - 1)]
        med_raw = float(np.median(raw_dxs))
        clean_dxs = [
            max(med_raw, dx - sp * 1.40) if (col_has_acc[i + 1] and dx > med_raw * 1.12) else dx
            for i, dx in enumerate(raw_dxs)
        ]
        med_dx = float(np.median(clean_dxs))

        # 情況 0：若有鎖定明確時值的欄位（如二分音符 2 拍 + 8 個十六分音符、或附點四分+八分交替）
        clean_units = (2.0, 1.5, 1.0, 0.75, 2.0 / 3.0, 0.5, 1.0 / 3.0, 0.25, 1.0 / 6.0, 0.125)
        if col_locked_durs and len(col_locked_durs) == K and any(d is not None for d in col_locked_durs):
            locked_sum = sum(d for d in col_locked_durs if d is not None)
            free_idxs = [i for i, d in enumerate(col_locked_durs) if d is None]
            if not free_idxs and abs(locked_sum - rem_beats) <= 0.05:
                out_locked: List[float] = []
                cur_b = start_beat
                for d in col_locked_durs:
                    out_locked.append(cur_b)
                    cur_b += float(d)
                return out_locked
            if free_idxs and locked_sum < rem_beats - 0.15:
                free_beats = rem_beats - locked_sum
                raw_tail_dx = max(sp * 0.75, (mx2 - col_xs[-1]) * 0.85)
                if len(clean_dxs) >= 2 and abs(clean_dxs[-1] - clean_dxs[-2]) <= max(1.0, clean_dxs[-1] * 0.25):
                    tail_dx = min(raw_tail_dx, clean_dxs[-1] * 1.05)
                else:
                    tail_dx = min(med_dx * 2.2, raw_tail_dx)
                all_step_dxs = clean_dxs + [tail_dx]
                free_dxs = [all_step_dxs[i] for i in free_idxs]
                med_free = float(np.median(free_dxs)) if free_dxs else 1.0
                unit_f = free_beats / float(len(free_idxs))
                is_clean_free = any(abs(unit_f - target) <= 0.015 for target in clean_units)
                if (
                    is_clean_free
                    and med_free > 1e-3
                    and max(free_dxs) <= med_free * 1.42
                    and min(free_dxs) >= med_free * 0.68
                ):
                    free_durs = [unit_f] * len(free_idxs)
                else:
                    fw = [max(1e-6, dx) ** 1.46 for dx in free_dxs]
                    fsum = max(1e-9, sum(fw))
                    free_durs = [max(1.0 / 12.0, round((w / fsum) * free_beats * 12.0) / 12.0) for w in fw]
                    # 校正四捨五入誤差到最後一個自由欄位
                    drift = free_beats - sum(free_durs)
                    if free_durs and free_durs[-1] + drift >= 0.08:
                        free_durs[-1] += drift
                step_durs = [0.0] * K
                fi_pos = 0
                for i in range(K):
                    if col_locked_durs[i] is not None:
                        step_durs[i] = float(col_locked_durs[i])
                    else:
                        step_durs[i] = free_durs[fi_pos]
                        fi_pos += 1
                out_mix: List[float] = []
                cur_b = start_beat
                for sd in step_durs:
                    out_mix.append(min(beats_per_measure - 0.05, max(start_beat, cur_b)))
                    cur_b += sd
                return out_mix

        # 情況 A：均勻細分節奏網格（如 12 個八分三連音、8 個八分音符、4 個四分音符、6 個拍點等）
        # 注意：嚴格要求間距真正均勻（ratio <= 1.32），避免把「4 個八分音符 + 8 個十六分音符（K=12，光學間距比 ~1.58）」誤判成 12 個均勻三連音！
        unit_b = rem_beats / float(K)
        is_clean_subdiv = any(abs(unit_b - target) <= 0.015 for target in clean_units)
        if (
            is_clean_subdiv
            and med_dx > 1e-3
            and max(clean_dxs) <= med_dx * 1.32
            and min(clean_dxs) >= med_dx * 0.74
        ):
            return [start_beat + c * unit_b for c in range(K)]

        # 情況 A2：首音較長（如四分音符 1.0 拍）接續一串均勻短音（如 12 個十六分音符，K=13，rem_beats=4.0）
        if K >= 5 and len(clean_dxs) >= 4:
            tail_dxs = clean_dxs[1:]
            med_tail = float(np.median(tail_dxs))
            if (
                med_tail > 1e-3
                and clean_dxs[0] >= med_tail * 1.55
                and max(tail_dxs) <= med_tail * 1.40
                and min(tail_dxs) >= med_tail * 0.68
            ):
                for head_cand in (2.0, 1.5, 1.0, 0.5):
                    if head_cand >= rem_beats - 0.15:
                        continue
                    u_tail = (rem_beats - head_cand) / float(K - 1)
                    if any(abs(u_tail - target) <= 0.012 for target in clean_units):
                        # 驗證光學比例合理（dx0 / med_tail ≈ (head_cand / u_tail)^0.66）
                        exp_ratio = (head_cand / u_tail) ** 0.66
                        obs_ratio = clean_dxs[0] / med_tail
                        if 0.68 * exp_ratio <= obs_ratio <= 1.48 * exp_ratio:
                            return [start_beat] + [start_beat + head_cand + i * u_tail for i in range(K - 1)]

        # 情況 B：4/4 拍經典「12 三連音 + 附點八分配十六分音符」（K=13，如月光奏鳴曲 M5, M6, M10, M11, M16, M23, M42）
        if K == 13 and abs(rem_beats - 4.0) <= 0.05 and med_dx > 1e-3 and max(clean_dxs) <= med_dx * 1.85:
            # 優先尋找正拍位置 (0, 3, 6, 9) 帶有附點之拍段，其十六分音符必落在該拍第 3 個三連音之後 (idx = b*3 + 2)
            dot_beats = [b_i for b_i in range(4) if (b_i * 3) < K and col_has_dot[b_i * 3]]
            if dot_beats:
                b_sel = dot_beats[-1]
            else:
                cand_slots = [2, 5, 8, 11]
                b_sel = min(range(4), key=lambda b_i: clean_dxs[cand_slots[b_i]])
            base_triplets = [t / 3.0 for t in range(12)]
            sixteenth_beat = float(b_sel) + 0.75
            all_13 = sorted(base_triplets + [sixteenth_beat])
            return [start_beat + b for b in all_13]

        # 情況 C：一般混合節奏（二分 + 四分 + 八分 + 十六分 + 休止間隔等）
        # 現代排版引擎（MuseScore/LilyPond/Finale）採光學對數間距 dx ∝ dur^0.66（八分比十六分間距約 1.58 倍而非 2 倍），
        # 因此以逆冪次 w = dx^1.52 還原真實節奏時值比例！
        raw_tail_dx = max(sp * 0.75, (mx2 - col_xs[-1]) * 0.85)
        if len(clean_dxs) >= 2 and abs(clean_dxs[-1] - clean_dxs[-2]) <= max(1.0, clean_dxs[-1] * 0.22):
            # 若小節尾端為連續等距短音群（如連串十六分音符），尾音時值直接對齊前一個音距，避免受小節線右留白拉伸
            tail_dx = min(raw_tail_dx, clean_dxs[-1] * 1.05)
        else:
            tail_dx = min(med_dx * 2.2, raw_tail_dx)
        step_dxs = clean_dxs + [tail_dx]
        step_w = [max(1e-6, dx) ** 1.46 for dx in step_dxs]
        total_w = sum(step_w)
        if total_w <= 1e-9:
            return [start_beat + c * (rem_beats / K) for c in range(K)]

        cum = 0.0
        out_beats: List[float] = []
        for w in step_w:
            b_raw = start_beat + (cum / total_w) * rem_beats
            # 輕柔吸附至 1/12 拍最小公倍網格（同時精準相容四分、八分、十六分 0.25 與三連音 1/3！）
            b_snap = round(b_raw * 12.0) / 12.0
            if out_beats and b_snap <= out_beats[-1] + 0.04:
                b_snap = min(beats_per_measure - 0.05, out_beats[-1] + (1.0 / 12.0))
            out_beats.append(max(start_beat, b_snap))
            cum += w
        return out_beats

    @classmethod
    def _build_system_measure_events(
        cls,
        staves: List[_VecStaff],
        staff_glyphs: List[List[_Glyph]],
        staff_infos: List[StaffInfo],
        grp: List[int],
        hand_tags: List[str],
        page_index: int,
        measure_number: int,
        mx1: float,
        mx2: float,
        m_beat_start: float,
        beats_per_measure: float,
        pw: float,
        ph: float,
        system_index: int,
    ) -> Tuple[List[MeasureInfo], List[NoteEvent]]:
        """以整個 System（雙手或全重奏聲部）統一水平時間軸建立本小節所有聲部之 NoteEvent"""
        sp0 = staves[grp[0]].sp
        m_infos: List[MeasureInfo] = []
        per_staff_chords: List[List[Tuple[float, List[_Glyph], bool, bool, bool]]] = []
        per_staff_graces: List[List[_Glyph]] = []
        per_staff_rests: List[List[_Glyph]] = []
        per_staff_accs: List[List[_Glyph]] = []

        # 計算整個系統（含本頁）正常符頭中位數寬高，用以精準辨識小尺寸裝飾音符頭 (約為正常符頭 65%~75%)
        sys_all_heads = [
            g for s_i in grp for g in staff_glyphs[s_i]
            if g.code in _ALL_NOTEHEADS
        ]
        if sys_all_heads:
            med_head_h = float(np.median([max(0.1, g.y1 - g.y0) for g in sys_all_heads]))
            med_head_w = float(np.median([max(0.1, g.x1 - g.x0) for g in sys_all_heads]))
        else:
            med_head_h = 0.0
            med_head_w = 0.0

        for s_i in grp:
            st = staves[s_i]
            sp = st.sp
            m_infos.append(
                MeasureInfo(
                    page_index=page_index,
                    staff_index=s_i,
                    measure_number=measure_number,
                    x_start_norm=mx1 / pw,
                    x_end_norm=mx2 / pw,
                    y_top_norm=st.y_top / ph,
                    y_bot_norm=st.y_bot / ph,
                    beat_start=m_beat_start,
                    beat_end=m_beat_start + beats_per_measure,
                )
            )
            gl_list = staff_glyphs[s_i]
            all_m_heads = [g for g in gl_list if g.code in _ALL_NOTEHEADS and (mx1 - 2.0) <= g.x <= (mx2 + 2.0)]
            if med_head_h > 0.5 and med_head_w > 0.5:
                grace_heads = [
                    g for g in all_m_heads
                    if (g.y1 - g.y0) < med_head_h * 0.82 and (g.x1 - g.x0) < med_head_w * 0.82
                ]
                heads = [
                    g for g in all_m_heads
                    if not ((g.y1 - g.y0) < med_head_h * 0.82 and (g.x1 - g.x0) < med_head_w * 0.82)
                ]
            else:
                grace_heads = []
                heads = all_m_heads
            grace_heads.sort(key=lambda g: (g.x, -g.y))
            per_staff_graces.append(grace_heads)

            accs = [g for g in gl_list if g.code in (_SHARPS | _FLATS | _NATURALS | _DOUBLE_SHARPS | _DOUBLE_FLATS) and (mx1 - sp * 1.5) <= g.x <= (mx2 + 2.0)]
            dots = [g for g in gl_list if g.code in _AUG_DOTS and mx1 <= g.x <= mx2 + sp]
            rests = sorted(
                [g for g in gl_list if g.code in _NON_WHOLE_RESTS and (mx1 - 1.0) <= g.x <= (mx2 + 1.0)],
                key=lambda g: g.x,
            )
            per_staff_accs.append(accs)
            per_staff_rests.append(rests)

            heads.sort(key=lambda g: (g.x, -g.y))
            strict_cols: List[List[_Glyph]] = []
            for h in heads:
                if strict_cols and abs(h.x - strict_cols[-1][0].x) <= sp * 0.72:
                    strict_cols[-1].append(h)
                else:
                    strict_cols.append([h])
            # 合併二度音程和弦（如 [F5] 與 [D5, G5] 水平錯開 ~1.0~1.3 sp 且任兩符頭垂直相鄰 <= 0.78 sp）
            raw_chords: List[List[_Glyph]] = []
            for col in strict_cols:
                if raw_chords:
                    prev_x = float(np.mean([g.x for g in raw_chords[-1]]))
                    cur_x = float(np.mean([g.x for g in col]))
                    if (
                        abs(cur_x - prev_x) <= sp * 1.45
                        and any(abs(g1.y - g2.y) <= sp * 0.78 for g1 in raw_chords[-1] for g2 in col)
                    ):
                        raw_chords[-1].extend(col)
                        continue
                raw_chords.append(list(col))

            ch_meta = []
            for c_grp in raw_chords:
                gx = float(np.mean([g.x for g in c_grp]))
                gy_min = min(g.y for g in c_grp)
                gy_max = max(g.y for g in c_grp)
                has_whole = any(g.code in _NOTEHEAD_WHOLE for g in c_grp)
                has_half = any(g.code in _NOTEHEAD_HALF for g in c_grp)
                has_dot = any(
                    (sp * 0.45 <= (d.x - gx) <= sp * 2.2) and (gy_min - sp <= d.y <= gy_max + sp)
                    for d in dots
                )
                ch_meta.append((gx, c_grp, has_whole, has_half, has_dot))
            per_staff_chords.append(ch_meta)

        # 收集全系統所有音符和弦 X 座標，群組為共用垂直欄位 (System Onset Columns)
        all_note_xs = sorted(gx for ch_list in per_staff_chords for (gx, _, _, _, _) in ch_list)
        if not all_note_xs:
            # 整個系統在此小節皆為休止
            combined_rest: List[NoteEvent] = []
            for pos_in_sys, s_i in enumerate(grp):
                st = staves[s_i]
                ne = NoteEvent(
                    event_index=0,
                    page_index=page_index,
                    staff_index=s_i,
                    measure_number=measure_number,
                    note_index_in_measure=1,
                    notes_in_measure=1,
                    x_norm=(0.5 * (mx1 + mx2)) / pw,
                    y_norm=(0.5 * (st.y_top + st.y_bot)) / ph,
                    beat_offset=m_beat_start,
                    duration_beats=beats_per_measure,
                    is_rest=True,
                    rest_measures=1,
                    note_name="整小節休止",
                    note_type="整小節休止",
                    clef=st.clef,
                    hand=hand_tags[pos_in_sys],
                    system_index=system_index,
                    part_name=staff_infos[s_i].part_name,
                    instrument_timbre=staff_infos[s_i].instrument_timbre,
                )
                m_infos[pos_in_sys].notes.append(ne)
                combined_rest.append(ne)
            return m_infos, combined_rest

        col_clusters: List[List[float]] = []
        for x_val in all_note_xs:
            if col_clusters and abs(x_val - float(np.mean(col_clusters[-1]))) <= sp0 * 0.78:
                col_clusters[-1].append(x_val)
            else:
                col_clusters.append([x_val])
        col_xs = [float(np.mean(cl)) for cl in col_clusters]

        # 若整個系統在第一顆音符之前共同存在前導休止符（即所有聲部拍 1 皆休止），累加前導休止拍數
        first_col_x = col_xs[0]
        leading_rest_beats = 0.0
        if first_col_x - mx1 > sp0 * 3.2:
            # 取擁有最早前導休止符的聲部估算系統前導空白拍數
            cand_lead = []
            for rests in per_staff_rests:
                lead_rs = [r for r in rests if r.x < first_col_x - sp0 * 1.1]
                if lead_rs:
                    cand_lead.append(sum(cls._rest_glyph_beats(r.code) for r in lead_rs))
            if cand_lead and len(cand_lead) == len(grp):
                leading_rest_beats = min(beats_per_measure - 0.25, min(cand_lead))

        # 標記每個欄位左側是否緊鄰臨時記號、是否含附點音符，以及是否具明確已知時值（例如全部聲部於此欄皆為二分音符）
        col_has_acc: List[bool] = []
        col_has_dot: List[bool] = []
        col_locked_durs: List[Optional[float]] = []
        for ci, cx in enumerate(col_xs):
            has_a = any(
                (sp0 * 0.35 <= (cx - a.x) <= sp0 * 2.6)
                for accs in per_staff_accs
                for a in accs
            )
            col_chords = [
                (hw, hh, hd)
                for ch_list in per_staff_chords
                for (gx, _, hw, hh, hd) in ch_list
                if abs(gx - cx) <= sp0 * 0.95
            ]
            has_d = any(hd for (_, _, hd) in col_chords)
            col_has_acc.append(has_a)
            col_has_dot.append(has_d)
            # 若此欄所有發聲聲部皆為空心二分音符（無任何聲部於此欄為較短實心音符），且總時長允許，鎖定此欄拍長為 2.0 / 3.0 拍
            if col_chords and all(hh and not hw for (hw, hh, _) in col_chords):
                all_dot_h = all(hd for (_, _, hd) in col_chords)
                col_locked_durs.append(3.0 if all_dot_h else 2.0)
            else:
                col_locked_durs.append(None)

        # 4/4 拍「附點四分 + 八分 + 附點四分 + 八分」(K=4, dot/no-dot/dot/no-dot) 直接鎖定精準時值 [1.5, 0.5, 1.5, 0.5]
        if (
            len(col_xs) == 4
            and abs((beats_per_measure - leading_rest_beats) - 4.0) <= 0.05
            and all(d is None for d in col_locked_durs)
            and col_has_dot == [True, False, True, False]
        ):
            col_locked_durs = [1.5, 0.5, 1.5, 0.5]

        col_beats = cls._solve_system_column_beats(
            col_xs=col_xs,
            col_has_acc=col_has_acc,
            col_has_dot=col_has_dot,
            mx1=mx1,
            mx2=mx2,
            sp=sp0,
            beats_per_measure=beats_per_measure,
            start_beat=leading_rest_beats,
            col_locked_durs=col_locked_durs,
        )
        col_step_durs = [
            max(0.08, (col_beats[c + 1] if c + 1 < len(col_beats) else beats_per_measure) - col_beats[c])
            for c in range(len(col_beats))
        ]

        # 為每個聲部依共用欄位時間軸建立精準 NoteEvent（含聲部前導休止事件，讓狀態列與游標完全吻合！）
        all_built: List[NoteEvent] = []
        for pos_in_sys, s_i in enumerate(grp):
            st = staves[s_i]
            sp = st.sp
            ch_meta = per_staff_chords[pos_in_sys]
            rests = per_staff_rests[pos_in_sys]
            accs = per_staff_accs[pos_in_sys]
            hand = hand_tags[pos_in_sys]
            p_name = staff_infos[s_i].part_name
            p_imb = staff_infos[s_i].instrument_timbre

            if not ch_meta:
                is_partial_rest = (
                    bool(rests)
                    and abs(sum(cls._rest_glyph_beats(r.code) for r in rests) - beats_per_measure) <= 0.25
                    and beats_per_measure < 3.5
                )
                if is_partial_rest:
                    r_type = (
                        "二分休止符" if beats_per_measure >= 1.75
                        else ("四分休止符" if beats_per_measure >= 0.85 else "八分休止符")
                    )
                    r_name = "休止"
                    r_ms = 0
                else:
                    r_type = "整小節休止"
                    r_name = "整小節休止"
                    r_ms = 1
                ne = NoteEvent(
                    event_index=0,
                    page_index=page_index,
                    staff_index=s_i,
                    measure_number=measure_number,
                    note_index_in_measure=1,
                    notes_in_measure=1,
                    x_norm=(0.5 * (mx1 + mx2)) / pw,
                    y_norm=(0.5 * (st.y_top + st.y_bot)) / ph,
                    beat_offset=m_beat_start,
                    duration_beats=beats_per_measure,
                    is_rest=True,
                    rest_measures=r_ms,
                    note_name=r_name,
                    note_type=r_type,
                    clef=st.clef,
                    hand=hand,
                    system_index=system_index,
                    part_name=p_name,
                    instrument_timbre=p_imb,
                )
                m_infos[pos_in_sys].notes.append(ne)
                all_built.append(ne)
                continue

            # 對齊此聲部每個和弦到最近的系統欄位索引
            col_indices = [
                min(range(len(col_xs)), key=lambda ci: abs(col_xs[ci] - gx))
                for (gx, _, _, _, _) in ch_meta
            ]
            staff_evs: List[NoteEvent] = []

            # 若本聲部首音晚於第 0 拍（如月光奏鳴曲 M5 / M10 / M23 右手開頭休止！），補入前導休止事件
            first_off = col_beats[col_indices[0]]
            if first_off >= 0.20:
                lead_rx = rests[0].x if (rests and rests[0].x < ch_meta[0][0]) else (0.5 * (mx1 + ch_meta[0][0]))
                r_type = "二分休止符" if first_off >= 1.75 else ("四分休止符" if first_off >= 0.85 else "八分休止符")
                staff_evs.append(
                    NoteEvent(
                        event_index=0,
                        page_index=page_index,
                        staff_index=s_i,
                        measure_number=measure_number,
                        note_index_in_measure=1,
                        notes_in_measure=1,
                        x_norm=lead_rx / pw,
                        y_norm=(0.5 * (st.y_top + st.y_bot)) / ph,
                        beat_offset=m_beat_start,
                        duration_beats=first_off,
                        is_rest=True,
                        note_name="休止",
                        note_type=r_type,
                        clef=st.clef,
                        hand=hand,
                        system_index=system_index,
                        part_name=p_name,
                        instrument_timbre=p_imb,
                    )
                )

            # 偵測本小節中段是否出現換譜號（例如大提琴由低音轉次中音譜號、鋼琴左手臨時轉高音譜號）
            mid_clefs = sorted(
                [
                    g for g in staff_glyphs[s_i]
                    if g.code in (_TREBLE_CLEFS | _BASS_CLEFS | _C_CLEFS)
                    and (mx1 - sp * 0.5) <= g.x <= (mx2 + sp * 0.5)
                    and g.x > st.header_end_x - sp * 0.5
                ],
                key=lambda g: g.x,
            )
            mc_idx = 0
            cur_clef = st.clef
            measure_acc_state: Dict[int, int] = {}
            for idx_c, ((gx, c_grp, has_whole, has_half, has_dot), c_idx) in enumerate(zip(ch_meta, col_indices)):
                while mc_idx < len(mid_clefs) and mid_clefs[mc_idx].x <= gx:
                    cg = mid_clefs[mc_idx]
                    if cg.code in _BASS_CLEFS:
                        cur_clef = "bass"
                    elif cg.code in _C_CLEFS:
                        cur_clef = "tenor" if abs(cg.y - st.y_lines[1]) < abs(cg.y - st.y_lines[2]) - sp * 0.15 else "alto"
                    elif cg.code in _TREBLE_CLEFS:
                        cur_clef = "treble"
                    st.clef = cur_clef
                    mc_idx += 1
                loc_off = col_beats[c_idx]
                next_staff_off = col_beats[col_indices[idx_c + 1]] if idx_c + 1 < len(ch_meta) else beats_per_measure
                next_staff_x = ch_meta[idx_c + 1][0] if idx_c + 1 < len(ch_meta) else mx2

                # 檢查此音與本行下一音之間是否有明確休止符（若有休止符，實心音符時長受該休止符截斷！）
                inter_rests = [r for r in rests if (gx + sp * 0.65) < r.x < (next_staff_x - sp * 0.45)]
                if has_whole:
                    dur_b = max(beats_per_measure - loc_off, col_step_durs[c_idx])
                elif has_half:
                    target_h = 3.0 if has_dot else 2.0
                    dur_b = min(beats_per_measure - loc_off, target_h)
                else:
                    max_solid = 1.5 if has_dot else 1.0
                    min_solid = 0.75 if has_dot else (
                        (1.0 / 3.0) if col_step_durs[c_idx] < 0.14 else col_step_durs[c_idx]
                    )
                    span_to_next = max(min_solid, next_staff_off - loc_off)
                    if inter_rests:
                        # 找第一個休止符對應的系統欄位拍點
                        rx0 = inter_rests[0].x
                        later_cols = [col_beats[ci] for ci in range(c_idx + 1, len(col_xs)) if col_xs[ci] >= rx0 - sp * 0.8]
                        if later_cols:
                            span_to_next = max(min_solid, later_cols[0] - loc_off)
                        else:
                            span_to_next = min_solid
                    dur_b = max(0.08, min(max_solid, min(beats_per_measure - loc_off, span_to_next)))

                mids: List[int] = []
                ys_n: List[float] = []
                names: List[str] = []
                is_hollow = has_whole or has_half

                for g in sorted(c_grp, key=lambda item: -item.y):
                    step = int(round((st.y_bot - g.y) / (sp * 0.5)))
                    near_acc = None
                    best_acc_dx = 1e9
                    for a in accs:
                        dx_a = g.x - a.x
                        # 垂直容差收緊至 0.42 sp (< 1 音階步長 0.5 sp)，杜絕相鄰音高（或前方裝飾音）的升降記號誤套到主音！
                        if (sp * 0.35 <= dx_a <= sp * 2.6) and abs(a.y - g.y) <= sp * 0.42:
                            if dx_a < best_acc_dx:
                                best_acc_dx = dx_a
                                near_acc = a
                    show_nat = False
                    if near_acc is not None:
                        if near_acc.code in _SHARPS:
                            measure_acc_state[step] = 1
                        elif near_acc.code in _FLATS:
                            measure_acc_state[step] = -1
                        elif near_acc.code in _NATURALS:
                            measure_acc_state[step] = 0
                            show_nat = True
                        elif near_acc.code in _DOUBLE_SHARPS:
                            measure_acc_state[step] = 2
                        elif near_acc.code in _DOUBLE_FLATS:
                            measure_acc_state[step] = -2

                    acc_ov = measure_acc_state.get(step, None)
                    mv, nm = _step_to_pitch(step, cur_clef, st.key_fifths, acc_override=acc_ov, show_natural=show_nat)
                    mids.append(mv)
                    ys_n.append(g.y / ph)
                    names.append(nm)

                rep_midi = mids[-1]
                rep_y = ys_n[-1]
                disp_name = "+".join(names) if len(names) <= 3 else f"{names[0]}..{names[-1]}({len(names)}音)"
                if dur_b >= 3.5:
                    n_type = "全音符 (1/1)"
                elif is_hollow:
                    n_type = "附點二分音符 (3/4)" if has_dot else "二分音符 (1/2)"
                elif 0.28 <= dur_b <= 0.39:
                    n_type = "八分三連音"
                elif dur_b < 0.28:
                    n_type = "十六分音符 (1/16)"
                elif 0.68 <= dur_b <= 0.82 and has_dot:
                    n_type = "附點八分音符 (3/16)"
                elif dur_b <= 0.60:
                    n_type = "八分音符 (1/8)"
                else:
                    n_type = "附點四分音符 (3/8)" if has_dot else "四分音符 (1/4)"

                staff_evs.append(
                    NoteEvent(
                        event_index=0,
                        page_index=page_index,
                        staff_index=s_i,
                        measure_number=measure_number,
                        note_index_in_measure=1,
                        notes_in_measure=1,
                        x_norm=gx / pw,
                        y_norm=rep_y,
                        beat_offset=m_beat_start + loc_off,
                        duration_beats=dur_b,
                        is_rest=False,
                        is_hollow=is_hollow,
                        is_dotted=has_dot,
                        midi_note=rep_midi,
                        note_name=disp_name,
                        note_type=n_type,
                        midi_notes=mids,
                        note_ys_norm=ys_n,
                        clef=cur_clef,
                        hand=hand,
                        system_index=system_index,
                        part_name=p_name,
                        instrument_timbre=p_imb,
                    )
                )

            # 附掛本聲部偵測到的裝飾音（不佔主拍格，置於其宿主主音前極短時間快速滑過！）
            grace_heads = per_staff_graces[pos_in_sys]
            if grace_heads and staff_evs:
                main_note_evs = [ev for ev in staff_evs if not ev.is_rest]
                if main_note_evs:
                    # 依最接近的右側主音分組（例如雙裝飾音 D5-Eb5 → F5）
                    host_groups: Dict[int, List[_Glyph]] = {}
                    for gg in grace_heads:
                        host_idx = None
                        for mi_h, mev in enumerate(main_note_evs):
                            if mev.x_norm * pw >= gg.x - sp * 0.4:
                                host_idx = mi_h
                                break
                        if host_idx is None:
                            host_idx = len(main_note_evs) - 1
                        host_groups.setdefault(host_idx, []).append(gg)
                    for host_idx, g_list in host_groups.items():
                        host_ev = main_note_evs[host_idx]
                        g_list.sort(key=lambda item: item.x)
                        n_g = len(g_list)
                        g_step_b = min(0.10, max(0.05, 0.24 / max(1, n_g)))
                        for gi_k, gg in enumerate(g_list):
                            g_step = int(round((st.y_bot - gg.y) / (sp * 0.5)))
                            g_acc_ov = measure_acc_state.get(g_step, None)
                            g_show_nat = False
                            for a in accs:
                                if (sp * 0.25 <= (gg.x - a.x) <= sp * 2.2) and abs(a.y - gg.y) <= sp * 0.42:
                                    if a.code in _SHARPS:
                                        g_acc_ov = 1
                                    elif a.code in _FLATS:
                                        g_acc_ov = -1
                                    elif a.code in _NATURALS:
                                        g_acc_ov = 0
                                        g_show_nat = True
                                    elif a.code in _DOUBLE_SHARPS:
                                        g_acc_ov = 2
                                    elif a.code in _DOUBLE_FLATS:
                                        g_acc_ov = -2
                                    break
                            g_mv, g_nm = _step_to_pitch(g_step, host_ev.clef or cur_clef, st.key_fifths, acc_override=g_acc_ov, show_natural=g_show_nat)
                            g_off = max(m_beat_start, host_ev.beat_offset - (n_g - gi_k) * g_step_b)
                            staff_evs.append(
                                NoteEvent(
                                    event_index=0,
                                    page_index=page_index,
                                    staff_index=s_i,
                                    measure_number=measure_number,
                                    note_index_in_measure=1,
                                    notes_in_measure=1,
                                    x_norm=gg.x / pw,
                                    y_norm=gg.y / ph,
                                    beat_offset=g_off,
                                    duration_beats=g_step_b,
                                    is_rest=False,
                                    is_grace=True,
                                    midi_note=g_mv,
                                    note_name=g_nm,
                                    note_type="裝飾音",
                                    midi_notes=[g_mv],
                                    note_ys_norm=[gg.y / ph],
                                    clef=host_ev.clef or cur_clef,
                                    hand=hand,
                                    system_index=system_index,
                                    part_name=p_name,
                                    instrument_timbre=p_imb,
                                )
                            )
                    staff_evs.sort(key=lambda e: (round(e.beat_offset, 4), 0 if e.is_grace else 1, e.x_norm))

            total_s_evs = len(staff_evs)
            for idx_e, sev in enumerate(staff_evs, start=1):
                sev.note_index_in_measure = idx_e
                sev.notes_in_measure = total_s_evs
                m_infos[pos_in_sys].notes.append(sev)
                all_built.append(sev)

        return m_infos, all_built
