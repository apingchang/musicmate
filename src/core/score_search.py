"""免費公版樂譜搜尋與下載引擎（Mutopia Project + IMSLP），無免費結果時提供合法付費平台連結。"""

from dataclasses import dataclass
import html as html_lib
import json
import os
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple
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


# 常見中文／英文作曲家別名對照表 -> (Mutopia 關鍵字, IMSLP 分類名)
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

USER_AGENT = "MusicMate/1.1 (+https://github.com/apingchang/musicmate)"


def resolve_composer_only(query: str) -> Optional[Tuple[str, str]]:
    """判斷輸入是否為「純作曲家姓名」（中英文皆可），若是則回傳 (Mutopia 關鍵字, IMSLP 分類名)"""
    q_clean = " ".join((query or "").strip().lower().split())
    if not q_clean:
        return None
    return COMPOSER_ALIASES.get(q_clean)


def build_paid_platform_links(query: str) -> List[ScoreSearchResult]:
    """建構合法付費正版樂譜平台搜尋連結（當免費公版庫查無結果時顯示）"""
    q = (query or "").strip()
    enc = urllib.parse.quote_plus(q)
    return [
        ScoreSearchResult(
            title=f"在 MuseScore 搜尋「{q}」",
            composer="正版授權／社群編曲",
            instrument="全樂器（支援 .mscz / .mxl / PDF）",
            opus="",
            source="MuseScore（付費／官方）",
            is_free=False,
            page_url=f"https://musescore.com/sheetmusic?text={enc}",
            license_info="付費正版／官方下載",
        ),
        ScoreSearchResult(
            title=f"在 Sheet Music Direct 搜尋「{q}」",
            composer="Hal Leonard 官方授權",
            instrument="鋼琴／弦樂／管樂／重奏（原生 PDF）",
            opus="",
            source="Sheet Music Direct（付費正版）",
            is_free=False,
            page_url=f"https://www.sheetmusicdirect.com/en-US/Search.aspx?query={enc}",
            license_info="付費正版",
        ),
        ScoreSearchResult(
            title=f"在 Musicnotes 搜尋「{q}」",
            composer="全球正版數位樂譜",
            instrument="各類樂器獨奏與重奏（原生 PDF）",
            opus="",
            source="Musicnotes（付費正版）",
            is_free=False,
            page_url=f"https://www.musicnotes.com/search/go?w={enc}",
            license_info="付費正版",
        ),
        ScoreSearchResult(
            title=f"在 Sheet Music Plus 搜尋「{q}」",
            composer="全球最大正版樂譜商店",
            instrument="古典／流行／電影配樂（PDF）",
            opus="",
            source="Sheet Music Plus（付費正版）",
            is_free=False,
            page_url=f"https://www.sheetmusicplus.com/en/search?q={enc}",
            license_info="付費正版",
        ),
    ]


class ScoreSearchService:
    """免費公版樂譜搜尋與檔案下載服務（Mutopia Project + IMSLP）"""

    @staticmethod
    def _http_get(url: str, timeout: float = 10.0) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()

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

    @classmethod
    def search(
        cls,
        query: str,
        instrument_filter: str = "",
    ) -> Tuple[List[ScoreSearchResult], bool]:
        """統一搜尋入口：
        - 若僅輸入作曲家名字（中英文皆支援），列出該作曲家在 Mutopia 與 IMSLP 的所有公版曲目供挑選下載；
        - 若輸入曲名或複合關鍵字，搜尋 Mutopia 與 IMSLP；
        - 若免費版本查無任何結果，自動回傳合法付費正版平台連結並標記 has_free = False。
        回傳 (results, has_free_results)。
        """
        q = (query or "").strip()
        if not q:
            return [], False

        comp_match = resolve_composer_only(q)
        free_results: List[ScoreSearchResult] = []

        if comp_match is not None:
            mutopia_kw, imslp_cat = comp_match
            # 純作曲家搜尋：多抓幾頁 Mutopia（最多 40 首可直接下載向量 PDF/MIDI）+ IMSLP 作曲家全目錄（最多 50 首）
            free_results.extend(cls.search_mutopia(mutopia_kw, instrument_filter=instrument_filter, max_pages=4))
            if not instrument_filter:
                free_results.extend(cls.search_imslp_by_composer(imslp_cat, limit=50))
            else:
                # 若指定樂器，於 IMSLP 進行作曲家 + 樂器組合搜尋
                free_results.extend(cls.search_imslp_keyword(f"{mutopia_kw} {instrument_filter}", limit=25))
        else:
            # 若輸入包含中文作曲家名（例如「貝多芬 春之奏鳴曲」），先替換為英文以利國際資料庫檢索
            q_search = q
            for zh_k, (en_kw, _) in COMPOSER_ALIASES.items():
                if any('\u4e00' <= ch <= '\u9fff' for ch in zh_k) and zh_k in q_search:
                    q_search = q_search.replace(zh_k, en_kw)
            free_results.extend(cls.search_mutopia(q_search, instrument_filter=instrument_filter, max_pages=2))
            imslp_q = f"{q_search} {instrument_filter}".strip() if instrument_filter else q_search
            free_results.extend(cls.search_imslp_keyword(imslp_q, limit=20))

        if free_results:
            return free_results, True

        # 免費公版庫查無結果 -> 列出付費正版平台連結供前往付費下載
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
