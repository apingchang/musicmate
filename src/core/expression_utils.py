"""樂譜表情記號、強弱力度 (Dynamics)、漸強漸弱 (Hairpins / cresc. / dim.)、延長記號 (Fermata) 與速度術語共用引擎"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# 標準強弱記號對應之音量倍率 (1.0 為無標記基準，mf=0.88, pp=0.44, ff=1.26)
DYNAMIC_VOLUME_MAP: Dict[str, float] = {
    "pppp": 0.24,
    "ppp": 0.30,
    "pp": 0.44,
    "p": 0.58,
    "mp": 0.74,
    "mf": 0.88,
    "f": 1.12,
    "ff": 1.26,
    "fff": 1.36,
    "ffff": 1.40,
}

# 突強與重音記號
ACCENT_MARKS = {"sf", "sfz", "fz", "rf", "rfz", "sfp", "fp", "sffz"}

# SMuFL (U+E520..U+E53F) 音樂字型強弱記號編碼表（嚴格依官方 SMuFL 1.4 規範）
SMUFL_DYNAMIC_CHAR_MAP: Dict[int, str] = {
    0xE520: "p",
    0xE521: "m",
    0xE522: "f",
    0xE523: "r",
    0xE524: "s",
    0xE525: "z",
    0xE526: "n",
    0xE527: "pppp",
    0xE528: "pppp",
    0xE529: "pppp",
    0xE52A: "ppp",
    0xE52B: "pp",
    0xE52C: "mp",
    0xE52D: "mf",
    0xE52E: "pf",
    0xE52F: "ff",
    0xE530: "fff",
    0xE531: "ffff",
    0xE532: "ffff",
    0xE533: "ffff",
    0xE534: "fp",
    0xE535: "fz",
    0xE536: "sf",
    0xE537: "sfp",
    0xE538: "sfpp",
    0xE539: "sfz",
    0xE53A: "sfzp",
    0xE53B: "sffz",
    0xE53C: "rf",
    0xE53D: "rfz",
    # Legacy Maestro / Petrucci / Opus / Sonata PUA (0xF000..0xF0FF)
    0xF070: "p",
    0xF066: "f",
    0xF050: "mp",
    0xF046: "mf",
    0xF0B9: "pp",
    0xF0EC: "ff",
    0xF053: "sf",
    0xF05A: "sfz",
}


def guess_instrument_from_text(text: str, clef: str = "") -> Tuple[str, str]:
    """從譜面文字（支援繁體中文、簡體中文、英/義/德/法文及常見縮寫）辨識樂器名稱與對應內建音色。
    回傳 (顯示說明標籤, 內建音色名稱)；若未辨識到明確樂器則回傳 ("", "")。
    """
    if not text:
        return ("", "")
    # 清除 OMR 辨識左側大括弧時常夾帶的邊界雜訊字元（如 'Oboe I. |' -> 'Oboe I.'）
    raw = text.strip().strip("|[]").strip()
    if not raw:
        return ("", "")
    low = raw.lower()
    low_clean = low.strip(".,;:()[]{}0123456789ivx-_/ ")

    # 依優先序比對（長詞優先，避免將 violoncello 誤歸入 violin 或 alto sax 誤歸入 alto）
    keyword_rules: Tuple[Tuple[Tuple[str, ...], str, str], ...] = (
        (("中音萨克斯", "中音薩克斯", "alto sax", "alto saxophone"), "中音薩克斯風", "薩克斯風"),
        (("次中音萨克斯", "次中音薩克斯", "tenor sax", "tenor saxophone"), "次中音薩克斯風", "薩克斯風"),
        (("高音萨克斯", "高音薩克斯", "soprano sax", "soprano saxophone"), "高音薩克斯風", "薩克斯風"),
        (("萨克斯", "薩克斯", "saxophone", "sax.", "sax"), "薩克斯風", "薩克斯風"),
        (("violoncello", "violoncelle", "大提琴", "cello", "vc.", "vlc", "vcl"), "大提琴", "大提琴"),
        (("低音提琴", "倍大提琴", "contrabass", "double bass", "kontrabass", "cb."), "低音提琴", "低音提琴"),
        (("中提琴", "viola", "bratsche", "vla"), "中提琴", "中提琴"),
        (("小提琴", "violin", "violino", "violine", "violon", "vln", "vl.", "vio.", "vn."), "小提琴", "小提琴"),
        (("长笛", "長笛", "短笛", "flute", "flauto", "flöte", "piccolo", "fl."), "長笛", "長笛"),
        (("单簧管", "單簧管", "竖笛", "豎笛", "黑管", "clarinet", "clarinetto", "klarinette", "cl."), "豎笛", "豎笛"),
        (("双簧管", "雙簧管", "英国管", "英國管", "oboe", "hautbois", "english horn", "cor anglais", "ob."), "雙簧管", "雙簧管"),
        (("低音管", "巴松", "大管", "bassoon", "fagotto", "fagott", "bsn", "fg."), "低音管", "低音管"),
        (("小号", "小號", "短号", "短號", "trumpet", "tromba", "trompete", "cornet", "tpt", "trp"), "小號", "小號"),
        (("法国号", "法國號", "圆号", "圓號", "长号", "長號", "大号", "大號", "french horn", "corni", "corno", "hörner", "waldhorn", "horn", "trombone", "tuba", "hn."), "法國號", "法國號"),
        (("古典吉他", "classical guitar"), "古典吉他", "古典吉他"),
        (("木吉他", "民谣吉他", "民謠吉他", "吉他", "acoustic guitar", "guitar", "chitarra", "gitarre"), "木吉他", "木吉他"),
        (("管风琴", "管風琴", "手风琴", "手風琴", "organ", "orgel", "orgue", "accordion"), "管風琴", "管風琴"),
        (("马林巴", "馬林巴", "木琴", "铁琴", "鐵琴", "marimba", "xylophone", "vibraphone"), "馬林巴", "馬林巴"),
        (("定音鼓", "timpani", "pauken", "timp"), "定音鼓", "定音鼓"),
        (("钢琴", "鋼琴", "pianoforte", "klavier", "piano", "pno", "pf"), "鋼琴", "鋼琴"),
    )
    # 檢查常見精確縮寫或子字串
    for kws, zh_disp, timbre_key in keyword_rules:
        for kw in kws:
            if len(kw) <= 3 and kw.isascii():
                # 短英文縮寫要求整詞或縮寫結尾匹配，避免一般英文單字誤觸
                kw_base = kw.rstrip(".")
                if low_clean == kw_base or low.startswith(kw_base + ".") or low.startswith(kw_base + " "):
                    return (raw if len(raw) <= 18 else zh_disp, timbre_key)
            else:
                if kw in low or kw in raw:
                    # 若原文含調性前綴（如 ♭E调中音萨克斯 / Clarinet in Bb），保留精簡原文說明
                    disp = raw.replace("调", "調").replace("萨克斯", "薩克斯").replace("长笛", "長笛").replace("单簧管", "單簧管").replace("双簧管", "雙簧管").replace("小号", "小號").replace("圆号", "圓號").replace("法国号", "法國號").replace("钢琴", "鋼琴")
                    return (disp if len(disp) <= 20 else zh_disp, timbre_key)

    if low_clean in ("vc", "vl", "vln", "vio", "vn", "vla", "fl", "cl", "ob", "bsn", "fg", "hn", "tpt", "pno", "pf"):
        short_map = {
            "vc": ("大提琴", "大提琴"),
            "vl": ("小提琴", "小提琴"),
            "vln": ("小提琴", "小提琴"),
            "vio": ("小提琴", "小提琴"),
            "vn": ("小提琴", "小提琴"),
            "vla": ("中提琴", "中提琴"),
            "fl": ("長笛", "長笛"),
            "cl": ("豎笛", "豎笛"),
            "ob": ("雙簧管", "雙簧管"),
            "bsn": ("低音管", "低音管"),
            "fg": ("低音管", "低音管"),
            "hn": ("法國號", "法國號"),
            "tpt": ("小號", "小號"),
            "pno": ("鋼琴", "鋼琴"),
            "pf": ("鋼琴", "鋼琴"),
        }
        return short_map[low_clean]

    if clef == "alto":
        return ("中提琴", "中提琴")
    return ("", "")


@dataclass
class ExpressionDirective:
    """單一音樂表情指令（強弱定點、漸強漸弱區間、突強重音、延長記號、奏法切換與速度／表情變化）"""
    kind: str               # "level" | "accent" | "cresc" | "dim" | "fermata" | "trill" | "mordent" | "turn" | "tech" | "mute" | "unmute" | "ottava" | "pedal" | "rehearsal" | "expr_text" | "accel" | "rit" | "a_tempo" | "tempo_rel" | "tempo_abs"
    beat_start: float
    beat_end: float = 0.0
    label: str = ""         # 如 "pp", "f", "sfz", "cresc.", "dim.", "<", ">", "𝄐", "pizz.", "arco", "+", "8va", "accel.", "rit.", "a tempo"
    staff_index: int = -1   # -1 表示全系統共用，>=0 表示特定聲部
    value: float = 0.0      # tempo_abs 之目標 BPM、tempo_rel 之速度倍率，或 ottava 之半音位移 (+12/-12)
    is_hidden: bool = False  # True 表示僅供演奏套用、不在譜面上繪製文字（如 .mscz 隱藏華彩加速標記）


def decode_smufl_dynamic_span(text: str) -> Optional[str]:
    """將含 SMuFL 強弱字元 (如 '\\ue520\\ue520' -> 'pp') 的字串解碼為標準力度符號"""
    if not text:
        return None
    parts: List[str] = []
    for ch in text:
        code = ord(ch)
        if code in SMUFL_DYNAMIC_CHAR_MAP:
            parts.append(SMUFL_DYNAMIC_CHAR_MAP[code])
        elif ch.isalpha():
            parts.append(ch.lower())
    joined = "".join(parts).strip()
    if joined in DYNAMIC_VOLUME_MAP or joined in ACCENT_MARKS:
        return joined
    return None


def parse_tempo_marking(text: str) -> Optional[int]:
    """從義大利／法／德文速度術語推斷合適的預設四分音符 BPM（僅於無明確數字 BPM 時作為音樂性預設）"""
    if not text:
        return None
    low = text.strip().lower().rstrip(".")
    # 排除長句說明文字（如 Si deve suonare...），僅匹配標題型速度標記
    if len(low) > 42:
        return None
    tempo_table: Tuple[Tuple[str, int], ...] = (
        ("prestissimo", 192),
        ("allegro molto vivace", 176),
        ("vivacissimo", 168),
        ("sehr schnell", 168),
        ("très vif", 164),
        ("allegrissimo", 160),
        ("presto agitato", 172),
        ("presto", 172),
        ("frischka", 156),
        ("schnell", 152),
        ("rasch", 148),
        ("vivace", 152),
        ("lebhaft", 144),
        ("vivo", 148),
        ("vif", 148),
        ("allegro assai", 144),
        ("allegro con brio", 140),
        ("allegro con fuoco", 144),
        ("allegro molto", 142),
        ("più allegro", 138),
        ("piu allegro", 138),
        ("allegro ma non troppo", 122),
        ("allegro non troppo", 120),
        ("allegro moderato", 116),
        ("allegretto", 108),
        ("allegro", 128),
        ("agitato", 132),
        ("animé", 126),
        ("bewegt", 120),
        ("con fuoco", 140),
        ("moderato", 96),
        ("modéré", 96),
        ("mäßig", 94),
        ("massig", 94),
        ("maestoso", 84),
        ("andantino", 84),
        ("poco moto", 76),
        ("andante con moto", 82),
        ("andante cantabile", 74),
        ("andante", 76),
        ("ruhig", 68),
        ("lassan", 64),
        ("larghetto", 63),
        ("adagio molto espressivo", 52),
        ("adagio sostenuto", 54),
        ("adagio cantabile", 54),
        ("adagio", 58),
        ("langsam", 54),
        ("sehr langsam", 46),
        ("un peu plus lent", 52),
        ("très lent", 46),
        ("lento", 52),
        ("lent", 52),
        ("largo", 46),
        ("grave", 42),
    )
    for kw, bpm_val in tempo_table:
        if low == kw or low.startswith(kw + " ") or low.endswith(" " + kw) or (f" {kw} " in f" {low} "):
            return bpm_val
    return None


def parse_all_expressions_from_text(text: str) -> List[Tuple[str, str, float]]:
    """從一段譜面文字中解析所有表情、奏法與速度指令（支援義／法／德文與複合寫法如 'p rit.'、'avec Sourdine'、'pressez'、'plus animez'、'pizz.'、'arco' 等）。
    回傳 [(kind, canonical_label, value), ...]。
    """
    if not text:
        return []

    results: List[Tuple[str, str, float]] = []

    # 1. 先分離開頭或內嵌之 SMuFL 強弱字元 (如 '\ue520 rit.' -> SMuFL 'p' + 文字 'rit.')
    smufl_chars: List[str] = []
    plain_chars: List[str] = []
    for ch in text:
        code = ord(ch)
        if code in SMUFL_DYNAMIC_CHAR_MAP:
            smufl_chars.append(SMUFL_DYNAMIC_CHAR_MAP[code])
        elif 0xE000 <= code <= 0xF8FF:
            continue
        else:
            plain_chars.append(ch)

    if smufl_chars:
        sm_joined = "".join(smufl_chars).strip()
        if sm_joined in ACCENT_MARKS:
            results.append(("accent", sm_joined, 0.0))
        elif sm_joined in DYNAMIC_VOLUME_MAP:
            results.append(("level", sm_joined, 0.0))

    raw_plain = "".join(plain_chars).strip()
    if not raw_plain:
        return results

    clean = " ".join(raw_plain.lower().split()).strip(",;:()[]")
    clean_no_dot = clean.strip(".")
    if not clean_no_dot:
        return results

    # 2. 若開頭有獨立強弱縮寫緊接其他表情字（如 'p rit.' / 'pp rit.' / 'f accel.' / 'mf espress.'）
    tokens = clean.split()
    rem_clean = clean
    if not smufl_chars and tokens:
        t0 = tokens[0].strip(".,;:()[]")
        if t0 in DYNAMIC_VOLUME_MAP:
            results.append(("level", t0, 0.0))
            rem_clean = " ".join(tokens[1:]).strip()
        elif t0 in ACCENT_MARKS:
            results.append(("accent", t0, 0.0))
            rem_clean = " ".join(tokens[1:]).strip()

    rem_nd = rem_clean.strip(".,;:()[]")
    if not rem_nd:
        return results

    # 3. 常見義／法／德文強弱、漸強漸弱與奏法表情術語（主強弱優先置前，讓複合片語如 sempre pianissimo e senza sordini 首項為強弱）
    if "più pp" in rem_clean or "piu pp" in rem_clean or "pianississimo" in rem_clean:
        results.append(("level", "ppp", 0.0))
    elif "pianissimo" in rem_clean or "delicatissimamente" in rem_clean or "sempre pp" in rem_clean:
        results.append(("level", "pp", 0.0))
    elif "fortissimo" in rem_clean or "sempre ff" in rem_clean:
        results.append(("level", "ff", 0.0))
    elif "mezzo forte" in rem_clean or "mezzoforte" in rem_clean:
        results.append(("level", "mf", 0.0))
    elif "mezzo piano" in rem_clean or "mezzopiano" in rem_clean:
        results.append(("level", "mp", 0.0))
    elif "sforzando" in rem_clean or "forzando" in rem_clean:
        results.append(("accent", "sfz", 0.0))
    elif rem_nd in ("sotto voce", "una corda"):
        results.append(("level", "pp", 0.0))
    elif any(k in rem_clean for k in ("passioné", "passione", "appassionato")):
        if not any(r[0] == "level" for r in results):
            results.append(("level", "f", 0.0))
    elif rem_nd in ("dolce", "cantabile", "espressivo", "espress") or "d'expression" in rem_clean:
        if not any(r[0] == "level" for r in results):
            results.append(("level", "mp" if ("espress" in rem_clean or "expression" in rem_clean or rem_nd == "cantabile") else "p", 0.0))

    if any(k in rem_clean for k in ("decresc", "dim.", "diminuendo", "smorz", "morendo", "calando", "perdendosi")) or rem_nd == "dim":
        results.append(("dim", "dim.", 0.0))
    if any(k in rem_clean for k in ("cresc.", "crescendo")) or rem_nd == "cresc":
        results.append(("cresc", "cresc.", 0.0))

    # 3b. 撥弦奏 (pizz. / arco) 與弱音器 (con sord. / avec Sourdine / senza sord.)
    if rem_nd in ("pizz", "pizzicato") or rem_clean.startswith("pizz."):
        results.append(("pizz", "pizz.", 0.0))
    elif rem_nd == "arco":
        results.append(("arco", "arco", 0.0))

    if any(k in rem_clean for k in ("senza sord", "ôtez la sourdine", "otez la sourdine", "ohne dämpfer", "ohne dampfer")):
        results.append(("unmute", "senza sord.", 0.0))
    elif any(k in rem_clean for k in ("con sord", "avec sourdine", "mit dämpfer", "mit dampfer")) or rem_nd in ("sordino", "sourdine"):
        results.append(("mute", "con sord.", 0.0))

    # 4. 速度變化表情記號（漸快、漸慢、回原速、稍快、稍慢；完整支援義／法／德文）
    if any(k in rem_clean for k in ("a tempo", "tempo i", "tempo primo", "in tempo", "tempo 1", "tempo giusto", "en mesure", "im takt", "erstes tempo")):
        lbl_at = "en mesure" if "en mesure" in rem_clean else "a tempo"
        results.append(("a_tempo", lbl_at, 1.0))
    elif any(k in rem_clean for k in ("plus animez", "plus animé")):
        results.append(("accel", "plus animez", 1.28))
    elif any(k in rem_clean for k in ("accel", "stringendo", "string.", "affrettando", "incalzando", "pressez", "animez", "drängend", "schneller")):
        lbl_ac = "pressez" if "pressez" in rem_clean else ("animez" if "animez" in rem_clean else "accel.")
        fac_ac = 1.18 if "animez" in rem_clean else 1.24
        results.append(("accel", lbl_ac, fac_ac))
    elif any(k in rem_clean for k in (
        "rit.", "ritard", "riten", "rall.", "rallent", "allarg", "slentando",
        "smorz", "morendo", "calando", "poco rit", "molto rit", "molto rall",
        "en retenant", "zurückhaltend", "langsamer",
    )) or rem_nd in ("rit", "rall", "allarg", "retenu"):
        scale_v = 0.66 if "molto" in rem_clean else (0.80 if "poco" in rem_clean else 0.72)
        lbl_v = (
            "rall." if "rall" in rem_clean
            else ("allarg." if "allarg" in rem_clean else ("en retenant" if "retenant" in rem_clean else "rit."))
        )
        results.append(("rit", lbl_v, scale_v))
    elif any(k in rem_clean for k in ("più mosso", "piu mosso", "animato", "con moto", "un poco animato")) or rem_nd == "vite":
        lbl_pm = "vite" if rem_nd == "vite" else "più mosso"
        results.append(("tempo_rel", lbl_pm, 1.22 if rem_nd == "vite" else 1.15))
    elif any(k in rem_clean for k in ("meno mosso", "tranquillo", "pesante", "sostenuto", "tenuto", "rubato")):
        if rem_nd not in ("sostenuto", "tenuto") or len(rem_clean) <= 14:
            results.append(("tempo_rel", rem_nd, 0.86))

    return results


def parse_expression_text(text: str) -> Optional[Tuple[str, str]]:
    """向下相容單一表情解析介面：回傳第一個匹配之 (kind, canonical_label)。"""
    items = parse_all_expressions_from_text(text)
    if not items:
        return None
    return (items[0][0], items[0][1])


def trill_upper_midi(midi_note: int, key_fifths: int = 0) -> int:
    """依調號 (key_fifths: -7..+7) 計算顫音 (tr)／波音／迴音對應的自然音階上方鄰音 MIDI 音高（+1 或 +2 半音）。"""
    if midi_note <= 0:
        return midi_note + 2
    # C 大調基準音階 pitch classes: C=0, D=2, E=4, F=5, G=7, A=9, B=11
    scale_pcs = [0, 2, 4, 5, 7, 9, 11]
    sharp_order = (3, 0, 4, 1, 5, 2, 6)  # F, C, G, D, A, E, B
    flat_order = (6, 2, 5, 1, 4, 0, 3)   # B, E, A, D, G, C, F
    kf = max(-7, min(7, int(key_fifths)))
    if kf > 0:
        for i in range(kf):
            scale_pcs[sharp_order[i]] = (scale_pcs[sharp_order[i]] + 1) % 12
    elif kf < 0:
        for i in range(-kf):
            scale_pcs[flat_order[i]] = (scale_pcs[flat_order[i]] - 1) % 12
    scale_set = sorted(set(scale_pcs))
    pc = midi_note % 12
    for offset in (1, 2):
        if (pc + offset) % 12 in scale_set:
            return min(108, midi_note + offset)
    return min(108, midi_note + 2)


def trill_lower_midi(midi_note: int, key_fifths: int = 0) -> int:
    """依調號 (key_fifths: -7..+7) 計算下波音／迴音 (Turn) 對應的自然音階下方鄰音 MIDI 音高（-1 或 -2 半音）。"""
    if midi_note <= 0:
        return max(21, midi_note - 2)
    scale_pcs = [0, 2, 4, 5, 7, 9, 11]
    sharp_order = (3, 0, 4, 1, 5, 2, 6)
    flat_order = (6, 2, 5, 1, 4, 0, 3)
    kf = max(-7, min(7, int(key_fifths)))
    if kf > 0:
        for i in range(kf):
            scale_pcs[sharp_order[i]] = (scale_pcs[sharp_order[i]] + 1) % 12
    elif kf < 0:
        for i in range(-kf):
            scale_pcs[flat_order[i]] = (scale_pcs[flat_order[i]] - 1) % 12
    scale_set = sorted(set(scale_pcs))
    pc = midi_note % 12
    for offset in (1, 2):
        if (pc - offset) % 12 in scale_set:
            return max(21, midi_note - offset)
    return max(21, midi_note - 2)


def _append_art_tag(cur_art: str, tag: str) -> str:
    if not cur_art:
        return tag
    parts = [p for p in cur_art.split(",") if p]
    if tag not in parts:
        parts.append(tag)
    return ",".join(parts)


def apply_expression_directives(
    events: list,
    directives: List[ExpressionDirective],
    beats_per_measure: float = 4.0,
    base_bpm: float = 0.0,
) -> None:
    """將收集到的所有表情指令（強弱記號、漸強漸弱開口線、cresc./dim.、突強、延長記號、
    裝飾音 tr/波音/迴音、琶音、撥弦 pizz./arco、弱音器 con sord./senza sord.、
    以及速度變化 accel. / rit. / rall. / a tempo / più mosso / 樂段換速）
    套用至全部 NoteEvent 的 `velocity_scale`、`dynamic_mark`、`tempo_scale`、`tempo_mark` 與 `articulation`。
    """
    if not events:
        return

    if not directives:
        # 即使無額外標記，若影像 OMR 已辨識重音或延長記號，仍給予對應力度加成
        for ev in events:
            if ev.is_rest:
                continue
            if "重音" in (ev.articulation or ""):
                ev.velocity_scale = 1.22
                ev.dynamic_mark = ">"
            elif "延長記號" in (ev.articulation or ""):
                ev.dynamic_mark = "𝄐"
        return

    levels = sorted(
        [d for d in directives if d.kind == "level"],
        key=lambda d: d.beat_start,
    )
    ramps = sorted(
        [d for d in directives if d.kind in ("cresc", "dim")],
        key=lambda d: d.beat_start,
    )
    accents = [d for d in directives if d.kind == "accent"]
    fermatas = [d for d in directives if d.kind == "fermata"]
    trills = [d for d in directives if d.kind == "trill"]
    mordents = [d for d in directives if d.kind in ("mordent", "lower_mordent")]
    turns = [d for d in directives if d.kind in ("turn", "inverted_turn")]
    arpeggios = [d for d in directives if d.kind == "arpeggio"]
    tempo_events = sorted(
        [d for d in directives if d.kind in ("accel", "rit", "a_tempo", "tempo_rel", "tempo_abs")],
        key=lambda d: d.beat_start,
    )

    # 解析跨系統聲部鍵值（用於 pizz./arco 與 con sord./senza sord. 狀態延續，不跨聲部誤染）
    def _part_key_of_ev(e_obj) -> str:
        pn = (getattr(e_obj, "part_name", "") or "").strip()
        if pn:
            return pn
        hd = (getattr(e_obj, "hand", "") or "").strip()
        if hd:
            return hd
        return f"staff_{getattr(e_obj, 'staff_index', 0)}"

    events_by_staff: dict = {}
    for e0 in events:
        events_by_staff.setdefault(getattr(e0, "staff_index", -9), []).append(e0)
    dir_pk_cache: dict = {}

    def _resolve_dir_part_key(d_obj: ExpressionDirective) -> str:
        if d_obj.staff_index < 0:
            return "*"
        did = id(d_obj)
        cached = dir_pk_cache.get(did)
        if cached is not None:
            return cached
        cands = events_by_staff.get(d_obj.staff_index)
        if cands:
            near = min(cands, key=lambda e0: abs(e0.beat_offset - d_obj.beat_start))
            res = _part_key_of_ev(near)
        else:
            res = f"staff_{d_obj.staff_index}"
        dir_pk_cache[did] = res
        return res

    pizz_switches: List[Tuple[float, str, bool]] = []
    mute_switches: List[Tuple[float, str, bool]] = []
    for d in directives:
        if d.kind in ("pizz", "arco"):
            pizz_switches.append((d.beat_start, _resolve_dir_part_key(d), d.kind == "pizz"))
        elif d.kind in ("mute", "unmute"):
            mute_switches.append((d.beat_start, _resolve_dir_part_key(d), d.kind == "mute"))
    pizz_switches.sort(key=lambda x: x[0])
    mute_switches.sort(key=lambda x: x[0])

    # 若第一小節內就有基礎力度標記（如開頭的 pp 或 sempre pianissimo），作為全曲初始力度！
    cur_label = "mf"
    cur_vel = DYNAMIC_VOLUME_MAP["mf"]
    if levels and levels[0].beat_start <= beats_per_measure * 0.9:
        cur_label = levels[0].label
        cur_vel = DYNAMIC_VOLUME_MAP.get(cur_label, cur_vel)

    # 預先補齊文字型 cresc. / dim. 的結束拍點（預設延伸 2 小節，或直到下一個明確強弱／反向指令／樂曲尾音）
    resolved_ramps: List[Tuple[float, float, str, str]] = []  # (b0, b1, kind, label)
    max_ev_beat = max((e.beat_offset for e in events if not e.is_rest), default=0.0)
    all_stop_beats = sorted(
        [d.beat_start for d in levels] + [d.beat_start for d in ramps]
    )
    for r in ramps:
        b0 = r.beat_start
        b1 = r.beat_end
        if b1 <= b0 + 0.15:
            next_stops = [sb for sb in all_stop_beats if sb > b0 + 0.25]
            default_end = b0 + beats_per_measure * 2.0
            if max_ev_beat > b0 + 0.25:
                default_end = min(default_end, max_ev_beat)
            b1 = min(default_end, next_stops[0]) if next_stops else default_end
        if b1 > b0 + 0.05:
            resolved_ramps.append((b0, b1, r.kind, r.label))

    # 預先解析速度漸變 (accel. / rit. / rall.) 區間結束拍點（延伸至下一個 a tempo / 反向換速，或預設 2 小節）
    resolved_tempo_ramps: List[Tuple[float, float, str, str, float]] = []  # (b0, b1, kind, label, factor)
    tempo_stop_beats = sorted([d.beat_start for d in tempo_events])
    for td in tempo_events:
        if td.kind not in ("accel", "rit"):
            continue
        b0 = td.beat_start
        b1 = td.beat_end
        if b1 <= b0 + 0.15:
            next_t_stops = [sb for sb in tempo_stop_beats if sb > b0 + 0.25]
            default_t_end = b0 + beats_per_measure * 2.0
            if max_ev_beat > b0 + 0.25:
                default_t_end = min(default_t_end, max_ev_beat)
            b1 = min(default_t_end, next_t_stops[0]) if next_t_stops else default_t_end
        if b1 > b0 + 0.05:
            fac = td.value if td.value > 0.1 else (1.24 if td.kind == "accel" else 0.72)
            resolved_tempo_ramps.append((b0, b1, td.kind, td.label, fac))

    tempo_steps = [d for d in tempo_events if d.kind in ("a_tempo", "tempo_rel", "tempo_abs")]
    eff_base_bpm = float(base_bpm) if base_bpm and base_bpm > 20 else 100.0

    # 依時間軸順序走訪所有事件，同步計算平滑力度曲線與速度曲線
    lvl_idx = 0
    active_ramp_idx = -1
    ramp_start_vel = cur_vel
    ramp_target_vel = cur_vel

    t_step_idx = 0
    section_tempo_scale = 1.0
    cur_tempo_scale = 1.0
    cur_tempo_label = ""
    active_tr_idx = -1
    tr_start_scale = 1.0
    tr_target_scale = 1.0

    sorted_evs = sorted(events, key=lambda e: (e.beat_offset, e.staff_index))
    for ev in sorted_evs:
        b = ev.beat_offset

        # 1. 套用所有 beat_start <= b + 0.08 的新定點強弱記號
        lvl_just_changed = False
        while lvl_idx < len(levels) and levels[lvl_idx].beat_start <= b + 0.08:
            cur_label = levels[lvl_idx].label
            cur_vel = DYNAMIC_VOLUME_MAP.get(cur_label, cur_vel)
            active_ramp_idx = -1
            lvl_just_changed = True
            lvl_idx += 1

        # 2. 檢查是否進入或正在某個漸強 / 漸弱區間 (hairpin < / > 或 cresc. / dim.)
        matched_r = -1
        for r_i, (rb0, rb1, _, _) in enumerate(resolved_ramps):
            if rb0 - 0.05 <= b <= rb1 + 0.05:
                # 若此拍剛好抵達漸變終點且已有新的定點強弱記號生效（如 cresc. -> f），直接採用新強弱！
                if lvl_just_changed and rb0 < b - 0.10 and b >= rb1 - 0.10:
                    continue
                matched_r = r_i
                break

        dyn_tag = cur_label
        vel = cur_vel

        if matched_r >= 0:
            rb0, rb1, r_kind, r_lbl = resolved_ramps[matched_r]
            if matched_r != active_ramp_idx:
                active_ramp_idx = matched_r
                ramp_start_vel = cur_vel
                # 若漸強/漸弱終點緊接明確強弱記號（如 cresc. ... f），平滑過渡至該目標值！
                end_lvl = next(
                    (lv for lv in levels if abs(lv.beat_start - rb1) <= beats_per_measure * 0.45 and lv.beat_start > rb0),
                    None,
                )
                if end_lvl is not None:
                    ramp_target_vel = DYNAMIC_VOLUME_MAP.get(end_lvl.label, cur_vel)
                elif r_kind == "cresc":
                    ramp_target_vel = min(1.36, ramp_start_vel + 0.30)
                else:
                    # 漸弱：若原本已是 pp (0.44)，仍可細膩漸弱至 ppp (0.28)
                    ramp_target_vel = max(0.26, ramp_start_vel - max(0.16, ramp_start_vel * 0.35))

            frac = max(0.0, min(1.0, (b - rb0) / max(0.10, rb1 - rb0)))
            vel = ramp_start_vel + frac * (ramp_target_vel - ramp_start_vel)
            cur_vel = vel  # 保留漸變後的力度，讓緊接其後的反向開口線 (< 接 >) 自然銜接回落！
            arrow = "<" if r_kind == "cresc" else ">"
            dyn_tag = f"{cur_label} {r_lbl}" if r_lbl not in ("<", ">") else f"{cur_label} {arrow}"
        else:
            active_ramp_idx = -1

        # 3. 檢查突強記號 (sf / sfz / fp / rfz) 或影像 OMR 重音
        hit_acc = next((ac for ac in accents if abs(ac.beat_start - b) <= 0.18), None)
        if hit_acc is not None:
            vel = min(1.40, max(vel + 0.28, 1.18))
            dyn_tag = hit_acc.label
            if hit_acc.label in ("fp", "sfp"):
                cur_label = "p"
                cur_vel = DYNAMIC_VOLUME_MAP["p"]
        elif "重音" in (ev.articulation or ""):
            vel = min(1.38, vel + 0.22)
            dyn_tag = f"{dyn_tag} >".strip()

        # 4. 檢查延長記號 (Fermata 𝄐) 與顫音記號 (Trill tr~~~~~)
        hit_ferm = any(abs(fm.beat_start - b) <= 0.22 for fm in fermatas)
        if hit_ferm or "延長記號" in (ev.articulation or ""):
            if "延長記號" not in (ev.articulation or ""):
                ev.articulation = (f"{ev.articulation},延長記號 (Fermata)" if ev.articulation else "延長記號 (Fermata)")
            if "𝄐" not in dyn_tag:
                dyn_tag = f"{dyn_tag} 𝄐".strip()

        if not ev.is_rest:
            ev_pk = _part_key_of_ev(ev)

            def _dir_matches_ev(d_obj: ExpressionDirective) -> bool:
                if d_obj.staff_index < 0 or d_obj.staff_index == ev.staff_index:
                    return True
                dpk = _resolve_dir_part_key(d_obj)
                return dpk == "*" or dpk == ev_pk

            hit_trill = any(
                _dir_matches_ev(tr)
                and (
                    abs(tr.beat_start - b) <= 0.22
                    or (tr.beat_end > tr.beat_start + 0.10 and (tr.beat_start - 0.15) <= b <= (tr.beat_end - 0.05))
                )
                for tr in trills
            )
            if hit_trill or "顫音" in (ev.articulation or ""):
                if "顫音" not in (ev.articulation or ""):
                    ev.articulation = _append_art_tag(ev.articulation, "顫音 (tr)")
                if "tr" not in dyn_tag.split():
                    dyn_tag = f"{dyn_tag} tr".strip()

            hit_mord = next(
                (
                    md for md in mordents
                    if _dir_matches_ev(md)
                    and abs(md.beat_start - b) <= 0.20
                ),
                None,
            )
            if hit_mord is not None:
                m_tag = "下波音 (Mordent)" if hit_mord.kind == "lower_mordent" else "波音 (Prall)"
                ev.articulation = _append_art_tag(ev.articulation, m_tag)

            hit_turn = next(
                (
                    tn for tn in turns
                    if _dir_matches_ev(tn)
                    and abs(tn.beat_start - b) <= 0.22
                ),
                None,
            )
            if hit_turn is not None:
                t_orn_tag = "逆迴音 (Inv.Turn)" if hit_turn.kind == "inverted_turn" else "迴音 (Turn)"
                ev.articulation = _append_art_tag(ev.articulation, t_orn_tag)

            hit_arp = any(
                _dir_matches_ev(ap)
                and abs(ap.beat_start - b) <= 0.20
                for ap in arpeggios
            )
            if hit_arp:
                ev.articulation = _append_art_tag(ev.articulation, "琶音 (Arpeggio)")

            # 套用跨系統 pizz./arco 與弱音器 con sord./senza sord. 狀態（不誤染其他聲部）
            if pizz_switches:
                active_pizz = None
                for sw_b, sw_pk, sw_on in pizz_switches:
                    if sw_b <= b + 0.08 and (sw_pk == "*" or sw_pk == ev_pk):
                        active_pizz = sw_on
                if active_pizz is True:
                    # 僅對非鋼琴鍵盤伴奏聲部套用撥弦（避免全系統掃描誤套鋼琴）
                    ev_imb = (getattr(ev, "instrument_timbre", "") or "").strip()
                    if ev_imb != "鋼琴" and "LH" not in ev_pk and "RH" not in ev_pk:
                        ev.articulation = _append_art_tag(ev.articulation, "撥弦 (Pizzicato)")

            if mute_switches:
                active_mute = False
                for sw_b, sw_pk, sw_on in mute_switches:
                    if sw_b <= b + 0.08 and (sw_pk == "*" or sw_pk == ev_pk):
                        active_mute = sw_on
                if active_mute:
                    ev_imb = (getattr(ev, "instrument_timbre", "") or "").strip()
                    if ev_imb != "鋼琴" and "LH" not in ev_pk and "RH" not in ev_pk:
                        ev.articulation = _append_art_tag(ev.articulation, "弱音器 (Mute)")
                        vel *= 0.86
                        if "sord." not in dyn_tag:
                            dyn_tag = f"{dyn_tag} sord.".strip()

        # 5. 套用速度表情變化（a tempo / più mosso / meno mosso / 樂段換速 Frischka / accel. / rit.）
        t_step_just_changed = False
        while t_step_idx < len(tempo_steps) and tempo_steps[t_step_idx].beat_start <= b + 0.08:
            ts_d = tempo_steps[t_step_idx]
            if ts_d.kind == "a_tempo":
                cur_tempo_scale = section_tempo_scale
                cur_tempo_label = "a tempo"
            elif ts_d.kind == "tempo_rel":
                mult = ts_d.value if ts_d.value > 0.1 else 1.0
                cur_tempo_scale = max(0.68, min(1.42, section_tempo_scale * mult))
                cur_tempo_label = ts_d.label
            elif ts_d.kind == "tempo_abs":
                if ts_d.value > 20.0:
                    # 曲中明確換速（如 Moderato 66 -> Lento 48 -> Allegro molto vivace 178）保留真實倍率 (0.45x..3.20x)
                    section_tempo_scale = max(0.45, min(3.20, ts_d.value / eff_base_bpm))
                    cur_tempo_scale = section_tempo_scale
                cur_tempo_label = ts_d.label
            active_tr_idx = -1
            t_step_just_changed = True
            t_step_idx += 1

        matched_tr = -1
        for tr_i, (tb0, tb1, _, _, _) in enumerate(resolved_tempo_ramps):
            if tb0 - 0.05 <= b <= tb1 + 0.05:
                if t_step_just_changed and tb0 < b - 0.10 and b >= tb1 - 0.10:
                    continue
                matched_tr = tr_i
                break

        t_scale = cur_tempo_scale
        t_tag = cur_tempo_label
        if matched_tr >= 0:
            tb0, tb1, tr_kind, tr_lbl, tr_fac = resolved_tempo_ramps[matched_tr]
            if matched_tr != active_tr_idx:
                active_tr_idx = matched_tr
                # 漸慢 (rit./rall.) 緊接在漸快 (accel.) 後方時，自基礎速度起算立刻明顯放慢，更符合真實音樂詮釋
                tr_start_scale = min(cur_tempo_scale, section_tempo_scale) if tr_kind == "rit" else cur_tempo_scale
                tr_target_scale = max(0.45, min(3.20, section_tempo_scale * tr_fac))
            t_frac = max(0.0, min(1.0, (b - tb0) / max(0.10, tb1 - tb0)))
            t_scale = tr_start_scale + t_frac * (tr_target_scale - tr_start_scale)
            cur_tempo_scale = t_scale
            t_tag = tr_lbl
        else:
            active_tr_idx = -1

        ev.velocity_scale = round(float(max(0.22, min(1.42, vel))), 3)
        ev.dynamic_mark = dyn_tag
        ev.tempo_scale = round(float(max(0.45, min(3.20, t_scale))), 3)
        ev.tempo_mark = t_tag


def _extract_hand_suffix(part_name: str) -> str:
    """從聲部名稱擷取手別後綴 ('RH' / 'LH' / '')，供跨系統同樂器統一比對。"""
    s = (part_name or "").strip()
    su = s.upper()
    if su.endswith(" RH") or su == "RH" or s.startswith("右手"):
        return "RH"
    if su.endswith(" LH") or su == "LH" or s.startswith("左手"):
        return "LH"
    return ""


def unify_score_part_names(analysis) -> None:
    """通用跨系統樂器名稱統一規則（適用所有 PDF / JPG / PNG / MusicXML / MuseScore / MIDI 樂譜）：
    以第 1 系統（或該聲部首次出現之完整標示）定義的標準聲部名稱與音色為準；
    後續系統若採用縮寫（如 Vn. / Pno. / Vla. / Vc.）、不同語言（如 小提琴 / 鋼琴）或省略標示，
    只要屬於同一樂器音色或同位置聲部，一律統一映射為標準名稱，避免重複產生多餘聲部開關或切換音色。
    """
    if analysis is None or not getattr(analysis, "pages", None):
        return

    # 預先統計各頁系統行數分布，找出整份樂譜的主要多聲部編制行數（例如 5 行管樂五重奏、4 行弦樂四重奏）
    # 用於防止掃描譜偶發某系統斷裂成較少行數時，產生多餘的「伴奏 N / 主奏」雜散聲部
    sys_len_counts: Dict[int, int] = {}
    for p in analysis.pages:
        staves = getattr(p, "staves", None) or []
        vis0 = set()
        for s_i, st in enumerate(staves):
            if s_i in vis0:
                continue
            s_ids = getattr(st, "system_staff_indices", None) or []
            if s_ids:
                g_ids = [idx for idx in s_ids if 0 <= idx < len(staves) and idx not in vis0]
            elif st.paired_staff_index is not None and 0 <= st.paired_staff_index < len(staves) and st.paired_staff_index not in vis0:
                g_ids = [s_i, st.paired_staff_index]
            else:
                g_ids = [s_i]
            if not g_ids:
                g_ids = [s_i]
            for idx in g_ids:
                vis0.add(idx)
            sys_len_counts[len(g_ids)] = sys_len_counts.get(len(g_ids), 0) + 1

    multi_counts = {k: v for k, v in sys_len_counts.items() if k >= 2 and v >= 2}
    dominant_len: Optional[int] = (
        max(multi_counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
        if multi_counts else None
    )

    # 依系統聲部數記憶各位置標準 (part_name, instrument_timbre)
    carry_by_len: Dict[int, List[Tuple[str, str]]] = {}
    # 依 (instrument_timbre, hand_suffix) 記憶唯一標準名稱（若同音色有多聲部如 Violin 1/2 則標為 None 避免誤併）
    canon_by_key: Dict[Tuple[str, str], Optional[str]] = {}

    def _register_canon(nm: str, imb: str) -> None:
        if not nm or not imb:
            return
        k = (imb, _extract_hand_suffix(nm))
        if k not in canon_by_key:
            canon_by_key[k] = nm
        elif canon_by_key[k] != nm:
            # 同一音色存在多個不同聲部名稱（例如 Violin 1 與 Violin 2），僅靠位置對齊而不做 key 合併
            canon_by_key[k] = None

    staff_lookup: Dict[Tuple[int, int], object] = {}

    for p in analysis.pages:
        staves = getattr(p, "staves", None) or []
        visited = set()
        for s_i, st in enumerate(staves):
            staff_lookup[(p.page_index, st.staff_index)] = st
            if s_i in visited:
                continue
            sys_ids = getattr(st, "system_staff_indices", None) or []
            if sys_ids:
                grp_ids = [idx for idx in sys_ids if 0 <= idx < len(staves) and idx not in visited]
            elif st.paired_staff_index is not None and 0 <= st.paired_staff_index < len(staves) and st.paired_staff_index not in visited:
                grp_ids = [s_i, st.paired_staff_index]
            else:
                grp_ids = [s_i]
            if not grp_ids:
                grp_ids = [s_i]
            for idx in grp_ids:
                visited.add(idx)

            grp = [staves[idx] for idx in grp_ids]
            g_len = len(grp)
            prev_meta = carry_by_len.get(g_len)

            # 預先解析本系統每個聲部的當前名稱與音色
            # 通用規則：沒有標示樂器時，主奏聲部 (pos == 0) 留空音色以跟隨 App 樂器設定，伴奏聲部 (pos >= 1) 預設為鋼琴！
            raw_meta: List[Tuple[str, str]] = []
            for pos, gs in enumerate(grp):
                nm = (gs.part_name or "").strip()
                imb = (gs.instrument_timbre or "").strip()
                if nm and not imb:
                    _, g_imb = guess_instrument_from_text(nm)
                    if g_imb:
                        imb = g_imb
                raw_meta.append((nm, imb))

            # 若為 3 行系統且下兩行（伴奏大譜表）未標示非鋼琴樂器，統一歸屬為鋼琴伴奏 RH / LH（與前奏 2 行鋼琴無縫合併！）
            is_3_staff_unlabeled_accomp = (
                g_len == 3
                and not raw_meta[1][1]
                and not raw_meta[2][1]
            )

            cur_meta: List[Tuple[str, str]] = []
            for pos, gs in enumerate(grp):
                nm, imb = raw_meta[pos]
                # 若本系統此行未偵測到任何樂器標示，且前系統相同聲部數已定義明確樂器名稱，優先沿用該樂器
                # （避免第 2 系統起省略或縮寫漏辨識時，被預先填成「伴奏 N (鋼琴)」而阻斷跨系統繼承！）
                if (
                    not nm
                    and not imb
                    and prev_meta is not None
                    and pos < len(prev_meta)
                    and prev_meta[pos][0]
                ):
                    nm, imb = prev_meta[pos]
                elif (
                    not nm
                    and not imb
                    and dominant_len is not None
                    and g_len < dominant_len
                    and dominant_len in carry_by_len
                ):
                    # 偶發斷裂之少行系統（例如 5 行總譜於某頁斷成 1~3 行）：直接對齊主編制聲部，不產生雜散「主奏／伴奏 N」
                    dom_meta = carry_by_len[dominant_len]
                    gs_clef = getattr(gs, "clef", "")
                    if gs_clef == "bass":
                        bass_cands = [m for m in dom_meta if m[1] in ("低音管", "大提琴", "低音提琴", "鋼琴") or m[0].endswith(" LH")]
                        nm, imb = bass_cands[min(pos, len(bass_cands) - 1)] if bass_cands else dom_meta[min(pos, len(dom_meta) - 1)]
                    else:
                        nm, imb = dom_meta[min(pos, len(dom_meta) - 1)]
                elif is_3_staff_unlabeled_accomp:
                    if pos == 0:
                        if not nm:
                            nm = "主奏"
                        # 主奏未標示樂器時維持 imb = ""，由 App 右上方樂器設定決定
                    elif pos == 1:
                        nm = canon_by_key.get(("鋼琴", "RH")) or "右手 RH"
                        imb = "鋼琴"
                    else:
                        nm = canon_by_key.get(("鋼琴", "LH")) or "左手 LH"
                        imb = "鋼琴"
                else:
                    if g_len >= 2 and not imb:
                        if pos == 0:
                            if not nm and g_len >= 3:
                                nm = "主奏"
                            # 主奏未標示樂器 -> 維持 imb = ""，跟隨 App 樂器設定
                        else:
                            # 伴奏聲部未標示樂器 -> 預設鋼琴（中音譜號仍保留中提琴）
                            if getattr(gs, "clef", "") == "alto":
                                imb = "中提琴"
                                if not nm:
                                    nm = "中提琴"
                            else:
                                imb = "鋼琴"
                                if not nm:
                                    nm = "左手 LH" if g_len == 2 else f"伴奏 {pos}"
                    elif not nm and imb:
                        if g_len == 2 and imb == "鋼琴":
                            nm = "Piano RH" if pos == 0 else "Piano LH"
                        else:
                            nm = imb
                cur_meta.append((nm, imb))

            resolved_meta: List[Tuple[str, str]] = []
            for pos, gs in enumerate(grp):
                nm, imb = cur_meta[pos]
                if prev_meta is not None and pos < len(prev_meta):
                    p_nm, p_imb = prev_meta[pos]
                    if p_nm:
                        if not nm:
                            nm, imb = p_nm, (p_imb or imb)
                        elif (not imb) or (not p_imb) or (imb == p_imb):
                            # 同一位置且屬於同一樂器（縮寫 Vn./Pno.、異語系、未標樂器或中途換譜號）-> 統一採用首次標準名稱
                            nm, imb = p_nm, (p_imb or imb)
                else:
                    # 系統聲部數不同（例如某行隱藏休止聲部）：若 (imb, hand_suffix) 有唯一標準名稱亦自動統一
                    if imb:
                        suf = _extract_hand_suffix(nm)
                        if not suf and g_len == 2 and imb == "鋼琴":
                            suf = "RH" if pos == 0 else "LH"
                        c_nm = canon_by_key.get((imb, suf))
                        if c_nm:
                            nm = c_nm

                resolved_meta.append((nm, imb))

            # 通用防碰撞保證：同一系統內若有兩行以上聲部同名（例如兩行皆辨識為 'Oboe' 或 'Fagotto'），
            # 自動補上序號區分，確保 N 行聲部永遠對應 N 個獨立發聲開關與音符狀態列（絕不漏掉聲部！）
            if g_len >= 2:
                name_counts: Dict[str, int] = {}
                for nm, _ in resolved_meta:
                    if nm:
                        name_counts[nm] = name_counts.get(nm, 0) + 1
                if any(cnt >= 2 for cnt in name_counts.values()):
                    seen_idx: Dict[str, int] = {}
                    deduped: List[Tuple[str, str]] = []
                    for nm, imb in resolved_meta:
                        if nm and name_counts.get(nm, 0) >= 2:
                            seen_idx[nm] = seen_idx.get(nm, 0) + 1
                            idx_n = seen_idx[nm]
                            if name_counts[nm] == 2 and imb == "鋼琴":
                                nm = f"{nm} RH" if idx_n == 1 else f"{nm} LH"
                            else:
                                nm = f"{nm} {idx_n}"
                        deduped.append((nm, imb))
                    resolved_meta = deduped

            for pos, gs in enumerate(grp):
                nm, imb = resolved_meta[pos]
                gs.part_name = nm
                gs.instrument_timbre = imb

                # 同步寫回該五線譜所有小節內之 NoteEvent
                for m_obj in getattr(gs, "measures", None) or []:
                    for ev in getattr(m_obj, "notes", None) or []:
                        if nm:
                            ev.part_name = nm
                        if imb:
                            ev.instrument_timbre = imb

            # 登錄系統標準表（僅在尚未記錄此聲部數、或本系統補齊了原本空白的聲部名稱時更新）
            if prev_meta is None:
                if any(nm for nm, _ in resolved_meta):
                    carry_by_len[g_len] = list(resolved_meta)
                    for nm, imb in resolved_meta:
                        _register_canon(nm, imb)
            else:
                updated = list(prev_meta)
                changed = False
                for pos, (nm, imb) in enumerate(resolved_meta):
                    if pos < len(updated) and not updated[pos][0] and nm:
                        updated[pos] = (nm, imb)
                        _register_canon(nm, imb)
                        changed = True
                if changed:
                    carry_by_len[g_len] = updated

    # 最後同步 page.events 與 analysis.events（涵蓋展開後的反覆演奏事件）
    for p in analysis.pages:
        for ev in getattr(p, "events", None) or []:
            st = staff_lookup.get((ev.page_index, ev.staff_index))
            if st is not None:
                if st.part_name:
                    ev.part_name = st.part_name
                if st.instrument_timbre:
                    ev.instrument_timbre = st.instrument_timbre
    for ev in getattr(analysis, "events", None) or []:
        st = staff_lookup.get((ev.page_index, ev.staff_index))
        if st is not None:
            if st.part_name:
                ev.part_name = st.part_name
            if st.instrument_timbre:
                ev.instrument_timbre = st.instrument_timbre

