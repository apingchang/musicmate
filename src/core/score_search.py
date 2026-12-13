"""多平台免費公版樂譜搜尋與下載引擎（Mutopia Project + Wikimedia Commons + Internet Archive + IMSLP），
無免費結果時自動提供合法付費正版平台連結（MuseScore / Sheet Music Direct / Musicnotes / Sheet Music Plus / Virtual Sheet Music）。
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import html as html_lib
import json
import os
from pathlib import Path
import re
from typing import Dict, Iterable, List, Optional, Tuple
import urllib.parse
import urllib.request


@dataclass
class ScoreSearchResult:
    """單筆樂譜搜尋結果（免費公版或付費正版平台連結）"""
    title: str
    composer: str
    instrument: str
    opus: str
    source: str
    is_free: bool
    pdf_url: str = ""
    midi_url: str = ""
    page_url: str = ""
    license_info: str = ""
    platform_id: str = ""  # "mutopia" | "wikimedia" | "archive" | "imslp" | "paid"


ALL_FREE_PLATFORMS: Tuple[str, ...] = ("mutopia", "wikimedia", "archive", "imslp")

PLATFORM_DISPLAY_NAMES: Dict[str, str] = {
    "mutopia": "Mutopia Project",
    "wikimedia": "Wikimedia Commons",
    "archive": "Internet Archive",
    "imslp": "IMSLP",
}

# 常見中文／英文作曲家別名對照表 -> (Mutopia/通用英文關鍵字, IMSLP 分類名)
COMPOSER_ALIASES: Dict[str, Tuple[str, str]] = {
    "貝多芬": ("Beethoven", "Beethoven, Ludwig van"),
    "beethoven": ("Beethoven", "Beethoven, Ludwig van"),
    "ludwig van beethoven": ("Beethoven", "Beethoven, Ludwig van"),
    "莫札特": ("Mozart", "Mozart, Wolfgang Amadeus"),
    "莫扎特": ("Mozart", "Mozart, Wolfgang Amadeus"),
    "mozart": ("Mozart", "Mozart, Wolfgang Amadeus"),
    "wolfgang amadeus mozart": ("Mozart", "Mozart, Wolfgang Amadeus"),
    "巴哈": ("Bach", "Bach, Johann Sebastian"),
    "巴赫": ("Bach", "Bach, Johann Sebastian"),
    "bach": ("Bach", "Bach, Johann Sebastian"),
    "johann sebastian bach": ("Bach", "Bach, Johann Sebastian"),
    "js bach": ("Bach", "Bach, Johann Sebastian"),
    "蕭邦": ("Chopin", "Chopin, Frédéric"),
    "肖邦": ("Chopin", "Chopin, Frédéric"),
    "chopin": ("Chopin", "Chopin, Frédéric"),
    "舒伯特": ("Schubert", "Schubert, Franz"),
    "schubert": ("Schubert", "Schubert, Franz"),
    "韋瓦第": ("Vivaldi", "Vivaldi, Antonio"),
    "維瓦爾第": ("Vivaldi", "Vivaldi, Antonio"),
    "vivaldi": ("Vivaldi", "Vivaldi, Antonio"),
    "柴可夫斯基": ("Tchaikovsky", "Tchaikovsky, Pyotr"),
    "柴科夫斯基": ("Tchaikovsky", "Tchaikovsky, Pyotr"),
    "tchaikovsky": ("Tchaikovsky", "Tchaikovsky, Pyotr"),
    "德布西": ("Debussy", "Debussy, Claude"),
    "德彪西": ("Debussy", "Debussy, Claude"),
    "debussy": ("Debussy", "Debussy, Claude"),
    "布拉姆斯": ("Brahms", "Brahms, Johannes"),
    "勃拉姆斯": ("Brahms", "Brahms, Johannes"),
    "brahms": ("Brahms", "Brahms, Johannes"),
    "孟德爾頌": ("Mendelssohn", "Mendelssohn, Felix"),
    "門德爾松": ("Mendelssohn", "Mendelssohn, Felix"),
    "mendelssohn": ("Mendelssohn", "Mendelssohn, Felix"),
    "海頓": ("Haydn", "Haydn, Joseph"),
    "海顿": ("Haydn", "Haydn, Joseph"),
    "haydn": ("Haydn", "Haydn, Joseph"),
    "李斯特": ("Liszt", "Liszt, Franz"),
    "liszt": ("Liszt", "Liszt, Franz"),
    "舒曼": ("Schumann", "Schumann, Robert"),
    "schumann": ("Schumann", "Schumann, Robert"),
    "帕格尼尼": ("Paganini", "Paganini, Niccolò"),
    "paganini": ("Paganini", "Paganini, Niccolò"),
    "韓德爾": ("Handel", "Handel, George Frideric"),
    "亨德爾": ("Handel", "Handel, George Frideric"),
    "handel": ("Handel", "Handel, George Frideric"),
    "德弗札克": ("Dvorak", "Dvořák, Antonín"),
    "德沃夏克": ("Dvorak", "Dvořák, Antonín"),
    "dvorak": ("Dvorak", "Dvořák, Antonín"),
    "薩拉沙泰": ("Sarasate", "Sarasate, Pablo de"),
    "薩拉薩蒂": ("Sarasate", "Sarasate, Pablo de"),
    "sarasate": ("Sarasate", "Sarasate, Pablo de"),
    "拉赫曼尼諾夫": ("Rachmaninoff", "Rachmaninoff, Sergei"),
    "拉赫瑪尼諾夫": ("Rachmaninoff", "Rachmaninoff, Sergei"),
    "聖桑": ("Saint-Saens", "Saint-Saëns, Camille"),
    "艾爾加": ("Elgar", "Elgar, Edward"),
    "克萊斯勒": ("Kreisler", "Kreisler, Fritz"),
    "維尼奧夫斯基": ("Wieniawski", "Wieniawski, Henryk"),
    "比才": ("Bizet", "Bizet, Georges"),
    "久石讓": ("Joe Hisaishi", "Hisaishi, Joe"),
    "拉赫曼尼諾夫": ("Rachmaninoff", "Rachmaninoff, Sergei"),
    "rachmaninoff": ("Rachmaninoff", "Rachmaninoff, Sergei"),
    "聖桑": ("Saint-Saens", "Saint-Saëns, Camille"),
    "saint-saens": ("Saint-Saens", "Saint-Saëns, Camille"),
    "薩提": ("Satie", "Satie, Erik"),
    "satie": ("Satie", "Satie, Erik"),
    "帕海貝爾": ("Pachelbel", "Pachelbel, Johann"),
    "pachelbel": ("Pachelbel", "Pachelbel, Johann"),
    "史特勞斯": ("Strauss", "Strauss Jr., Johann"),
    "strauss": ("Strauss", "Strauss Jr., Johann"),
    "拉威爾": ("Ravel", "Ravel, Maurice"),
    "ravel": ("Ravel", "Ravel, Maurice"),
    "葛利格": ("Grieg", "Grieg, Edvard"),
    "grieg": ("Grieg", "Grieg, Edvard"),
    "艾爾加": ("Elgar", "Elgar, Edward"),
    "elgar": ("Elgar", "Elgar, Edward"),
}

# 常見中文曲名／曲式／樂器關鍵字轉英文（讓中文搜尋在多國公版樂譜庫同樣精準命中）
PIECE_TITLE_ALIASES: Dict[str, str] = {
    "春之奏鳴曲": "Spring Violin Sonata",
    "月光奏鳴曲": "Moonlight Sonata",
    "月光": "Moonlight",
    "給愛麗絲": "Fur Elise",
    "致愛麗絲": "Fur Elise",
    "土耳其進行曲": "Turkish March",
    "卡農": "Canon",
    "四季": "Four Seasons",
    "小星星": "Twinkle",
    "夢幻曲": "Traumerei",
    "天鵝": "Swan",
    "命運交響曲": "Symphony No. 5",
    "田園交響曲": "Symphony No. 6",
    "弦樂四重奏": "String Quartet",
    "奏鳴曲": "Sonata",
    "協奏曲": "Concerto",
    "交響曲": "Symphony",
    "前奏曲": "Prelude",
    "賦格": "Fugue",
    "夜曲": "Nocturne",
    "練習曲": "Etude",
    "小夜曲": "Serenade",
    "圓舞曲": "Waltz",
    "華爾滋": "Waltz",
    "小步舞曲": "Minuet",
    "進行曲": "March",
    "幻想曲": "Fantasia",
    "安魂曲": "Requiem",
    "彌撒": "Mass",
    "小提琴": "Violin",
    "中提琴": "Viola",
    "大提琴": "Cello",
    "鋼琴": "Piano",
    "長笛": "Flute",
    "吉他": "Guitar",
    "流浪者之歌": "Zigeunerweisen",
    "吉普賽之歌": "Zigeunerweisen",
    "卡門幻想曲": "Carmen Fantasy",
    "查爾達斯": "Czardas",
    "查爾達什": "Czardas",
    "天空之城": "Castle in the Sky",
    "卡農": "Canon in D",
    "愛的禮讚": "Salut d'Amour",
    "愛的致意": "Salut d'Amour",
    "四季": "Four Seasons",
    "天鵝湖": "Swan Lake",
    "胡桃鉗": "Nutcracker",
    "魔笛": "Magic Flute",
    "梁祝": "Butterfly Lovers",
    "野蜂飛舞": "Flight of the Bumblebee",
    "夢幻曲": "Traumerei",
    "愛之悲": "Liebesleid",
    "愛之喜": "Liebesfreud",
    "美麗的羅絲瑪琳": "Schon Rosmarin",
    "拉德茨基進行曲": "Radetzky March",
    "藍色多瑙河": "Blue Danube",
    "蝙蝠": "Die Fledermaus",
    "魔鬼的顫音": "Devil's Trill",
    "無伴奏": "Partita",
}

USER_AGENT = "MusicMate/1.1 (+https://github.com/apingchang/musicmate)"
_ZH_EN_TRANSLATION_CACHE: Dict[str, str] = {}


def resolve_composer_only(query: str) -> Optional[Tuple[str, str]]:
    """判斷輸入是否為「純作曲家姓名」（中英文皆可），若是則回傳 (Mutopia 關鍵字, IMSLP 分類名)"""
    q_clean = " ".join((query or "").strip().lower().split())
    if not q_clean:
        return None
    return COMPOSER_ALIASES.get(q_clean)


def normalize_search_query(query: str) -> str:
    """將中文作曲家與常見中文曲名／曲式關鍵字轉譯為國際英文檢索詞（原文已為英文時維持不變）"""
    q_out = (query or "").strip()
    if not q_out:
        return ""
    for zh_k, (en_kw, _) in COMPOSER_ALIASES.items():
        if any("\u4e00" <= ch <= "\u9fff" for ch in zh_k) and zh_k in q_out:
            q_out = q_out.replace(zh_k, f" {en_kw} ")
    for zh_p, en_p in PIECE_TITLE_ALIASES.items():
        if zh_p in q_out:
            q_out = q_out.replace(zh_p, f" {en_p} ")
    return " ".join(q_out.split())


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in (text or ""))


def translate_query_to_english(query: str, allow_online: bool = True) -> str:
    """將中文曲名／作曲家自動翻譯為英文檢索詞（優先使用內建音樂詞典，若仍有中文則透過線上翻譯自動轉譯）。"""
    q_norm = normalize_search_query(query)
    if not q_norm or not _has_cjk(q_norm) or not allow_online:
        return q_norm
    if q_norm in _ZH_EN_TRANSLATION_CACHE:
        return _ZH_EN_TRANSLATION_CACHE[q_norm]
    try:
        enc = urllib.parse.quote(q_norm)
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=en&dt=t&q={enc}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        translated = "".join(
            str(seg[0]) for seg in (data[0] if isinstance(data, list) and data else [])
            if isinstance(seg, list) and seg and seg[0]
        ).strip()
        if translated:
            _ZH_EN_TRANSLATION_CACHE[q_norm] = translated
            return translated
    except Exception:
        pass
    return q_norm


def build_paid_platform_links(query: str) -> List[ScoreSearchResult]:
    """建構合法付費正版樂譜平台搜尋連結（當免費公版庫查無結果或使用者切換檢視時顯示；中文自動翻譯為英文填入平台搜尋框）"""
    q_orig = (query or "").strip()
    q_en = translate_query_to_english(q_orig) if _has_cjk(q_orig) else q_orig
    q_disp = f"{q_orig} ({q_en})" if (q_en and q_en.lower() != q_orig.lower()) else q_orig
    enc = urllib.parse.quote_plus(q_en or q_orig)
    return [
        ScoreSearchResult(
            title=f"在 MuseScore 搜尋「{q_disp}」",
            composer="正版授權／社群編曲",
            instrument="全樂器（支援 .mscz / .mxl / PDF）",
            opus="",
            source="MuseScore（付費／官方）",
            is_free=False,
            page_url=f"https://musescore.com/sheetmusic?text={enc}",
            license_info="付費正版／官方下載",
            platform_id="paid",
        ),
        ScoreSearchResult(
            title=f"在 Sheet Music Direct 搜尋「{q_disp}」",
            composer="Hal Leonard 官方授權",
            instrument="鋼琴／弦樂／管樂／重奏（原生 PDF）",
            opus="",
            source="Sheet Music Direct（付費正版）",
            is_free=False,
            page_url=f"https://www.sheetmusicdirect.com/en-US/Search.aspx?query={enc}",
            license_info="付費正版",
            platform_id="paid",
        ),
        ScoreSearchResult(
            title=f"在 Musicnotes 搜尋「{q_disp}」",
            composer="全球正版數位樂譜",
            instrument="各類樂器獨奏與重奏（原生 PDF）",
            opus="",
            source="Musicnotes（付費正版）",
            is_free=False,
            page_url=f"https://www.musicnotes.com/search/go?w={enc}",
            license_info="付費正版",
            platform_id="paid",
        ),
        ScoreSearchResult(
            title=f"在 Sheet Music Plus 搜尋「{q_disp}」",
            composer="全球最大正版樂譜商店",
            instrument="古典／流行／電影配樂（PDF）",
            opus="",
            source="Sheet Music Plus（付費正版）",
            is_free=False,
            page_url=f"https://www.sheetmusicplus.com/en/search?q={enc}",
            license_info="付費正版",
            platform_id="paid",
        ),
        ScoreSearchResult(
            title=f"在 Virtual Sheet Music 搜尋「{q_disp}」",
            composer="專業古典與爵士數位樂譜",
            instrument="古典／弦樂／鋼琴／重奏（PDF + MIDI）",
            opus="",
            source="Virtual Sheet Music（付費正版）",
            is_free=False,
            page_url=f"https://www.virtualsheetmusic.com/search/?q={enc}",
            license_info="付費正版",
            platform_id="paid",
        ),
    ]


class ScoreSearchService:
    """多平台免費公版樂譜搜尋與下載服務（Mutopia + Wikimedia Commons + Internet Archive + IMSLP）"""

    @staticmethod
    def _http_get(url: str, timeout: float = 10.0) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()

    # ------------------------------------------------------------------
    # 平台 1：Mutopia Project（免費 LilyPond 原生向量 PDF + MIDI）
    # ------------------------------------------------------------------
    @classmethod
    def _parse_mutopia_html(cls, html_text: str) -> List[ScoreSearchResult]:
        """解析 Mutopia Project make-table.cgi HTML 結果表"""
        results: List[ScoreSearchResult] = []
        tables = re.findall(r'<table[^>]*result-table[^>]*>(.*?)</table>', html_text, re.S | re.I)
        for tbl in tables:
            rows = re.findall(r'<tr[^>]*>(.*?)</tr>', tbl, re.S | re.I)
            if len(rows) < 2:
                continue
            tds0 = [html_lib.unescape(re.sub(r'<[^>]+>', '', td)).strip() for td in re.findall(r'<td[^>]*>(.*?)</td>', rows[0], re.S | re.I)]
            tds1 = [html_lib.unescape(re.sub(r'<[^>]+>', '', td)).strip() for td in re.findall(r'<td[^>]*>(.*?)</td>', rows[1], re.S | re.I)]
            title = tds0[0] if len(tds0) > 0 else ""
            composer = re.sub(r'^by\s+', '', tds0[1], flags=re.I).strip() if len(tds0) > 1 else ""
            opus = tds0[2].replace("\xa0", "").strip() if len(tds0) > 2 else ""
            instrument = re.sub(r'^for\s+', '', tds1[0], flags=re.I).strip() if len(tds1) > 0 else ""
            style = tds1[2].strip() if len(tds1) > 2 else ""

            m_a4 = re.search(r'href="([^"]+-a4\.pdf)"', tbl, re.I)
            m_let = re.search(r'href="([^"]+-let\.pdf)"', tbl, re.I)
            m_any_pdf = re.search(r'href="([^"]+\.pdf)"', tbl, re.I)
            pdf_url = (m_a4 or m_let or m_any_pdf).group(1) if (m_a4 or m_let or m_any_pdf) else ""

            m_mid = re.search(r'href="([^"]+\.mid)"', tbl, re.I)
            midi_url = m_mid.group(1) if m_mid else ""

            m_info = re.search(r'href="(piece-info\.cgi\?id=\d+)"', tbl, re.I)
            page_url = f"https://www.mutopiaproject.org/cgibin/{m_info.group(1)}" if m_info else "https://www.mutopiaproject.org/"

            if not title or (not pdf_url and not midi_url):
                continue

            results.append(
                ScoreSearchResult(
                    title=f"{title} ({opus})" if opus else title,
                    composer=composer,
                    instrument=instrument or style or "未標示",
                    opus=opus,
                    source="Mutopia Project（免費向量 PDF）",
                    is_free=True,
                    pdf_url=pdf_url,
                    midi_url=midi_url,
                    page_url=page_url,
                    license_info="Public Domain / CC",
                    platform_id="mutopia",
                )
            )
        return results

    @classmethod
    def search_mutopia(
        cls,
        query: str,
        instrument_filter: str = "",
        max_pages: int = 3,
    ) -> List[ScoreSearchResult]:
        """搜尋 Mutopia Project（支援多頁抓取，可直接下載原生向量 PDF 與 MIDI）"""
        all_items: List[ScoreSearchResult] = []
        seen_urls = set()
        q_enc = urllib.parse.quote_plus(query)
        inst_enc = urllib.parse.quote_plus(instrument_filter) if instrument_filter else ""

        for pg_i in range(max(1, max_pages)):
            startat = pg_i * 10
            url = (
                f"https://www.mutopiaproject.org/cgibin/make-table.cgi"
                f"?searchingfor={q_enc}&Instrument={inst_enc}&preview=0&startat={startat}"
            )
            try:
                raw = cls._http_get(url, timeout=9.0).decode("utf-8", errors="ignore")
            except Exception:
                break
            page_items = cls._parse_mutopia_html(raw)
            if not page_items:
                break
            added = 0
            for it in page_items:
                key = it.pdf_url or it.midi_url or it.title
                if key not in seen_urls:
                    seen_urls.add(key)
                    all_items.append(it)
                    added += 1
            if len(page_items) < 10 or added == 0:
                break
        return all_items

    # ------------------------------------------------------------------
    # 平台 2：Wikimedia Commons（官方 API，海量公版樂譜 PDF 直接一鍵下載）
    # ------------------------------------------------------------------
    @classmethod
    def search_wikimedia(
        cls,
        query: str,
        instrument_filter: str = "",
        limit: int = 20,
    ) -> List[ScoreSearchResult]:
        """搜尋 Wikimedia Commons 公版樂譜 PDF（單次 API 直接回傳可下載 PDF 連結）"""
        q_parts = [query.strip()]
        if instrument_filter:
            q_parts.append(instrument_filter.strip())
        q_str = " ".join(p for p in q_parts if p)
        sr = f"{q_str} filetype:pdf score"
        url = (
            "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            f"&gsrnamespace=6&gsrsearch={urllib.parse.quote(sr)}&gsrlimit={limit}"
            "&prop=imageinfo&iiprop=url|size&format=json"
        )
        try:
            data = json.loads(cls._http_get(url, timeout=9.0).decode("utf-8", errors="ignore"))
        except Exception:
            return []
        pages = data.get("query", {}).get("pages", {})
        if not isinstance(pages, dict):
            return []

        results: List[ScoreSearchResult] = []
        for pg in pages.values():
            raw_title = (pg.get("title") or "").strip()
            ii_list = pg.get("imageinfo") or []
            if not raw_title or not ii_list:
                continue
            pdf_url = (ii_list[0].get("url") or "").strip()
            if not pdf_url.lower().endswith(".pdf"):
                continue
            clean_title = re.sub(r'^File:', '', raw_title, flags=re.I)
            clean_title = re.sub(r'\.pdf$', '', clean_title, flags=re.I).replace("_", " ").strip()
            page_url = (ii_list[0].get("descriptionurl") or "").strip() or (
                "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(raw_title.replace(" ", "_"))
            )
            results.append(
                ScoreSearchResult(
                    title=clean_title,
                    composer=query.strip() if resolve_composer_only(query) else "Wikimedia 公版貢獻",
                    instrument=instrument_filter or "PDF 樂譜",
                    opus="",
                    source="Wikimedia（免費 PDF）",
                    is_free=True,
                    pdf_url=pdf_url,
                    midi_url="",
                    page_url=page_url,
                    license_info="Public Domain / CC",
                    platform_id="wikimedia",
                )
            )
        return results

    # ------------------------------------------------------------------
    # 平台 3：Internet Archive Sheet Music（官方 JSON API，海量古典與歷史公版 PDF）
    # ------------------------------------------------------------------
    @classmethod
    def search_internet_archive(
        cls,
        query: str,
        instrument_filter: str = "",
        limit: int = 20,
    ) -> List[ScoreSearchResult]:
        """搜尋 Internet Archive 公版樂譜書庫（支援曲名、作曲家與樂器關鍵字）"""
        q_clean = re.sub(r'["()]+', ' ', query).strip()
        if not q_clean:
            return []
        if instrument_filter:
            q_expr = f'({q_clean}) AND ({instrument_filter}) AND (subject:"sheet music" OR subject:"scores" OR collection:sheetmusic OR collection:imslp) AND mediatype:texts'
        else:
            q_expr = f'({q_clean}) AND (subject:"sheet music" OR subject:"scores" OR collection:sheetmusic OR collection:imslp) AND mediatype:texts'
        url = (
            "https://archive.org/advancedsearch.php?"
            f"q={urllib.parse.quote(q_expr)}"
            "&fl[]=identifier&fl[]=title&fl[]=creator"
            f"&rows={limit}&output=json"
        )
        try:
            data = json.loads(cls._http_get(url, timeout=9.0).decode("utf-8", errors="ignore"))
        except Exception:
            return []
        docs = data.get("response", {}).get("docs", [])
        results: List[ScoreSearchResult] = []
        for doc in docs:
            ident = (doc.get("identifier") or "").strip()
            title = (doc.get("title") or "").strip()
            if not ident or not title:
                continue
            raw_creator = doc.get("creator")
            if isinstance(raw_creator, list):
                creator = ", ".join(str(c).strip() for c in raw_creator[:2] if c)
            else:
                creator = str(raw_creator or "").strip()
            results.append(
                ScoreSearchResult(
                    title=title,
                    composer=creator or "Internet Archive",
                    instrument=instrument_filter or "歷史／公版樂譜 PDF",
                    opus="",
                    source="Internet Archive（免費公版）",
                    is_free=True,
                    pdf_url="",
                    midi_url="",
                    page_url=f"https://archive.org/details/{urllib.parse.quote(ident)}",
                    license_info="Public Domain",
                    platform_id="archive",
                )
            )
        return results

    # ------------------------------------------------------------------
    # 平台 4：IMSLP（國際樂譜圖書館，全球最全古典公版總譜與分譜）
    # ------------------------------------------------------------------
    @classmethod
    def search_imslp_by_composer(cls, imslp_category: str, limit: int = 50) -> List[ScoreSearchResult]:
        """依作曲家分類列出 IMSLP 該作曲家所有公版曲目"""
        url = (
            "https://imslp.org/api.php?action=query&list=categorymembers"
            f"&cmtitle={urllib.parse.quote('Category:' + imslp_category)}"
            f"&cmlimit={limit}&cmnamespace=0&format=json"
        )
        try:
            data = json.loads(cls._http_get(url, timeout=9.0).decode("utf-8", errors="ignore"))
        except Exception:
            return []
        members = data.get("query", {}).get("categorymembers", [])
        results: List[ScoreSearchResult] = []
        for m in members:
            full_t = (m.get("title") or "").strip()
            if not full_t:
                continue
            title_clean, comp_clean = cls._split_imslp_title(full_t, fallback_composer=imslp_category)
            page_url = "https://imslp.org/wiki/" + urllib.parse.quote(full_t.replace(" ", "_"))
            results.append(
                ScoreSearchResult(
                    title=title_clean,
                    composer=comp_clean,
                    instrument="IMSLP 完整總譜／分譜",
                    opus="",
                    source="IMSLP（免費公版庫）",
                    is_free=True,
                    pdf_url="",
                    midi_url="",
                    page_url=page_url,
                    license_info="Public Domain",
                    platform_id="imslp",
                )
            )
        return results

    @classmethod
    def search_imslp_keyword(cls, query: str, limit: int = 20) -> List[ScoreSearchResult]:
        """依曲名／關鍵字搜尋 IMSLP 公版樂譜"""
        url = (
            "https://imslp.org/api.php?action=query&list=search"
            f"&srsearch={urllib.parse.quote(query)}&srlimit={limit}&format=json"
        )
        try:
            data = json.loads(cls._http_get(url, timeout=9.0).decode("utf-8", errors="ignore"))
        except Exception:
            return []
        hits = data.get("query", {}).get("search", [])
        results: List[ScoreSearchResult] = []
        for h in hits:
            full_t = (h.get("title") or "").strip()
            if not full_t or ":" in full_t:
                continue
            title_clean, comp_clean = cls._split_imslp_title(full_t)
            page_url = "https://imslp.org/wiki/" + urllib.parse.quote(full_t.replace(" ", "_"))
            results.append(
                ScoreSearchResult(
                    title=title_clean,
                    composer=comp_clean,
                    instrument="IMSLP 完整總譜／分譜",
                    opus="",
                    source="IMSLP（免費公版庫）",
                    is_free=True,
                    pdf_url="",
                    midi_url="",
                    page_url=page_url,
                    license_info="Public Domain",
                    platform_id="imslp",
                )
            )
        return results

    @staticmethod
    def _split_imslp_title(full_title: str, fallback_composer: str = "") -> Tuple[str, str]:
        """將 IMSLP 標題 'Piano Sonata No.14, Op.27 No.2 (Beethoven, Ludwig van)' 拆為 (曲名, 作曲家)"""
        m = re.match(r'^(.*)\(([^()]+)\)\s*$', full_title)
        if m:
            return m.group(1).strip(), m.group(2).strip()
        return full_title, fallback_composer

    # ------------------------------------------------------------------
    # 多平台並行彙整搜尋入口
    # ------------------------------------------------------------------
    @classmethod
    def search(
        cls,
        query: str,
        instrument_filter: str = "",
        platforms: Optional[Iterable[str]] = None,
    ) -> Tuple[List[ScoreSearchResult], bool]:
        """多平台並行統一搜尋入口：
        - 同步並行查詢 Mutopia Project、Wikimedia Commons、Internet Archive、IMSLP 四大公版免費平台；
        - 支援以 `platforms` 參數篩選指定平台（預設全選）；
        - 若僅輸入作曲家名字（中英文皆支援），自動列出該作曲家在各平台的完整公版曲目；
        - 若免費版本查無任何結果，自動回傳 5 大合法付費正版平台連結並標記 has_free = False。
        回傳 (results, has_free_results)。
        """
        q = (query or "").strip()
        if not q:
            return [], False

        active_platforms = [
            p for p in (list(platforms) if platforms is not None else list(ALL_FREE_PLATFORMS))
            if p in ALL_FREE_PLATFORMS
        ]
        if not active_platforms:
            active_platforms = list(ALL_FREE_PLATFORMS)

        comp_match = resolve_composer_only(q)
        q_en = comp_match[0] if comp_match is not None else translate_query_to_english(q)

        tasks: Dict[str, Tuple] = {}
        if "mutopia" in active_platforms:
            tasks["mutopia"] = (
                cls.search_mutopia,
                (q_en,),
                {"instrument_filter": instrument_filter, "max_pages": 4 if comp_match else 2},
            )
        if "wikimedia" in active_platforms:
            tasks["wikimedia"] = (
                cls.search_wikimedia,
                (q_en,),
                {"instrument_filter": instrument_filter, "limit": 20},
            )
        if "archive" in active_platforms:
            tasks["archive"] = (
                cls.search_internet_archive,
                (q_en,),
                {"instrument_filter": instrument_filter, "limit": 20},
            )
        if "imslp" in active_platforms:
            if comp_match is not None and not instrument_filter:
                tasks["imslp"] = (cls.search_imslp_by_composer, (comp_match[1],), {"limit": 50})
            else:
                imslp_q = f"{q_en} {instrument_filter}".strip() if instrument_filter else q_en
                tasks["imslp"] = (cls.search_imslp_keyword, (imslp_q,), {"limit": 25 if comp_match else 20})

        per_platform: Dict[str, List[ScoreSearchResult]] = {k: [] for k in active_platforms}
        if len(tasks) == 1:
            p_key, (fn, args, kwargs) = next(iter(tasks.items()))
            try:
                per_platform[p_key] = fn(*args, **kwargs)
            except Exception:
                per_platform[p_key] = []
        else:
            with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
                fut_map = {
                    pool.submit(fn, *args, **kwargs): p_key
                    for p_key, (fn, args, kwargs) in tasks.items()
                }
                for fut in as_completed(fut_map):
                    p_key = fut_map[fut]
                    try:
                        per_platform[p_key] = fut.result() or []
                    except Exception:
                        per_platform[p_key] = []

        # 依「可直接一鍵下載優先」順序彙整：Mutopia -> Wikimedia -> Internet Archive -> IMSLP
        free_results: List[ScoreSearchResult] = []
        seen_keys = set()
        for p_key in ("mutopia", "wikimedia", "archive", "imslp"):
            if p_key not in per_platform:
                continue
            for it in per_platform[p_key]:
                dedup_k = it.pdf_url or it.page_url or f"{p_key}:{it.title.lower()}"
                if dedup_k not in seen_keys:
                    seen_keys.add(dedup_k)
                    free_results.append(it)

        if free_results:
            return free_results, True

        # 免費公版庫查無結果 -> 列出合法付費正版平台連結供前往付費下載
        return build_paid_platform_links(q), False

    @classmethod
    def download_file(cls, url: str, dest_dir: str, filename_hint: str = "") -> Path:
        """下載樂譜檔案（.pdf / .mid）至本機資料夾並回傳完整路徑"""
        target_dir = Path(dest_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        parsed = urllib.parse.urlparse(url)
        url_basename = os.path.basename(parsed.path) or "score.pdf"
        ext = Path(url_basename).suffix.lower() or ".pdf"

        if filename_hint:
            safe_stem = re.sub(r'[\\/:*?"<>|]+', "_", filename_hint).strip(" ._")[:80]
            fname = f"{safe_stem}{ext}" if safe_stem else url_basename
        else:
            fname = url_basename

        out_path = target_dir / fname
        data = cls._http_get(url, timeout=25.0)
        out_path.write_bytes(data)
        return out_path
