#!/usr/bin/env python3
"""Layer 2 phonology-vs-Hanzi OCR audit and Layer 3 queue exporter for MacIver (1926)."""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import audit_rey1926_ocr as ar  # noqa: E402
import parse_maciver1926 as pm  # noqa: E402
import parse_rey1926 as pr  # noqa: E402

MAC_AUTH_WHITELIST: dict[str, set[str]] = dict(ar.AUTH_WHITELIST)
for k, vals in {
    "粮": {"liong", "liang"},
    "脫": {"tod", "tad"},
    "脱": {"tod", "tad"},
    "脚": {"giog", "giag"},
    "腳": {"giog", "giag"},
    "為": {"vui", "vi"},
    "爲": {"vui", "vi"},
    "眾": {"zhung", "zung"},
    "衆": {"zhung", "zung"},
    "教": {"gau", "giau"},
    "敎": {"gau", "giau"},
    "着": {"chog", "zhog", "chag", "zhag", "deu"},
    "著": {"chog", "zhog", "zhu", "du"},
    "唔": {"m", "ng", "mu"},
    "冇": {"mo", "mau"},
    "嗎": {"ma", "mo"},
    "呢": {"ni", "li", "ne"},
    "那": {"na", "la", "nai"},
    "哪": {"na", "la", "a"},
    "佢": {"gi", "ki", "gia", "kia"},
    "佢": {"gi", "ki", "gia", "kia"},
    "子": {"zii", "zi", "zu", "ze", "zai"},
    "仔": {"zii", "zi", "zai", "ze"},
    "給": {"gib", "geb"},
    "說": {"shod", "sod", "suod"},
    "去": {"hi", "ki", "hu", "ku"},
    "來": {"loi", "lai", "le"},
    "不": {"bud", "bu"},
    "之": {"zhi", "zhii", "zi", "zii"},
    "是": {"shi", "shii", "si", "sii"},
    "事": {"shi", "shii", "si", "sii"},
    "時": {"shi", "shii", "si", "sii"},
    "詩": {"shi", "shii", "si", "sii"},
    "使": {"shi", "shii", "si", "sii"},
    "死": {"si", "sii"},
    "四": {"si", "sii"},
    "自": {"cii", "ci", "zii", "zi"},
    "字": {"cii", "ci", "zii", "zi"},
    "辭": {"cii", "ci", "sii"},
    "詞": {"cii", "ci", "sii"},
    "師": {"sii", "si", "shii"},
    "思": {"sii", "si"},
    "私": {"sii", "si"},
    "絲": {"sii", "si"},
    "此": {"cii", "ci"},
    "次": {"cii", "ci"},
    "置": {"zhi", "zhii"},
    "知": {"di", "dii", "zhi", "zhii"},
    "只": {"zhi", "zhii", "zhid", "zid"},
    "隻": {"zhag", "chag", "zheg", "zhiag"},
    "打": {"da", "ta"},
    "个": {"ge", "ke", "go"},
    "個": {"ge", "ke", "go"},
    "這": {"lia", "ia", "zhe", "li", "ye"},
    "喺": {"he", "hai"},
    "係": {"he", "hi"},
    "裡": {"li", "le", "e", "di"},
    "哩": {"li", "le", "e"},
    "里": {"li", "le"},
    "與": {"i", "iu", "ngi"},
    "以": {"i", "yi"},
    "已": {"i", "yi"},
    "而": {"i", "ngi", "yi"},
    "爾": {"ngi", "i"},
    "魚": {"ng", "ngi", "ngiu"},
    "五": {"ng", "ngu"},
    "吳": {"ng", "ngu"},
    "午": {"ng", "ngu"},
    "逆": {"niag", "ngiag", "ngig"},
    "你": {"ni", "ngi", "nyi"},
    "年": {"nien", "ngien"},
    "牛": {"ngiu", "ngeu", "ngieu"},
    "月": {"ngied", "nied", "ngiad"},
    "日": {"ngid", "nid", "id"},
    "人": {"ngin", "nin", "in"},
    "熱": {"ngied", "nied", "ngiad"},
    "入": {"ngib", "nib", "ib"},
    "肉": {"ngiug", "niug", "ngiog"},
    "玉": {"ngiug", "niug", "ngiog"},
    "義": {"ngi", "ni", "yi"},
    "二": {"ngi", "ni", "e"},
    "耳": {"ngi", "ni"},
    "兒": {"ngi", "ni", "i"},
    "銀": {"ngiun", "ngin", "nin"},
    "言": {"ngien", "nien"},
    "眼": {"ngan", "ngian"},
    "顏": {"ngan", "ngian"},
    "看": {"kon", "kan"},
    "聽": {"tang", "tin", "tiang"},
    "食": {"shid", "shud", "siid", "sid"},
    "得": {"ded", "ted", "de"},
    "到": {"dau", "do", "to"},
    "倒": {"dau", "do", "to"},
    "度": {"du", "tu", "do"},
    "多": {"do", "to"},
    "都": {"du", "tu", "do"},
    "無": {"vu", "mo", "mu"},
    "有": {"iu", "yu", "ieu"},
    "又": {"iu", "yu"},
    "要": {"iau", "oi"},
    "愛": {"oi", "ai"},
    "說": {"shod", "sod", "suod"},
    "話": {"va", "fa", "gua"},
    "好": {"hau", "ho"},
    "還": {"han", "van", "fan"},
    "再": {"zoi", "zai"},
    "在": {"coi", "zai", "cai"},
    "財": {"coi", "cai"},
    "菜": {"coi", "cai"},
    "才": {"coi", "cai"},
    "來": {"loi", "lai"},
    "開": {"koi", "hoi", "kai"},
    "海": {"hoi", "hai"},
    "害": {"hoi", "hai"},
    "該": {"goi", "gai"},
    "改": {"goi", "gai"},
    "代": {"toi", "dai", "tai"},
    "待": {"toi", "dai", "tai"},
    "袋": {"toi", "dai", "tai"},
    "大": {"tai", "dai", "to"},
    "太": {"tai", "dai"},
    "坐": {"co", "zo"},
    "做": {"zo", "co"},
    "說": {"shod", "sod"},
    "出": {"chud", "zhud"},
    "轉": {"zhon", "zhan", "zhong"},
    "船": {"shon", "shan"},
    "水": {"shui", "sui"},
    "說": {"shod", "sod"},
    "用": {"iung", "yung", "iong"},
    "容": {"iung", "yung", "iong"},
    "欲": {"iug", "iog"},
    "一": {"id", "i", "yid", "yit"},
    "他": {"ta", "gi"},
    "她": {"gi", "ta"},
    "我": {"ngai", "ngo", "nga"},
    "阿": {"a", "o"},
    "啊": {"a", "o"},
    "了": {"liau", "le", "lo"},
    "兩": {"liong", "leong", "liang"},
    "量": {"liong", "leong", "liang"},
    "良": {"liong", "leong", "liang"},
    "涼": {"liong", "leong", "liang"},
    "亮": {"liong", "leong", "liang"},
    "將": {"ziong", "ziang", "zhiong"},
    "想": {"siong", "siang", "shiong"},
    "相": {"siong", "siang", "shiong"},
    "像": {"ciong", "siong", "ziang"},
    "香": {"hiong", "hiang"},
    "向": {"hiong", "hiang"},
    "強": {"kiong", "giang", "kiang"},
    "講": {"gong", "giang"},
    "上": {"shong", "song", "shang"},
    "下": {"ha", "hia"},
    "家": {"ga", "gia"},
    "嫁": {"ga", "gia"},
    "假": {"ga", "gia"},
    "價": {"ga", "gia"},
    "蝦": {"ha", "hia"},
    "牙": {"nga", "ngia"},
    "怕": {"pa", "pia"},
    "花": {"fa", "hua"},
    "火": {"fo", "huo"},
    "貨": {"fo", "huo"},
    "歡": {"fon", "fan", "fuan"},
    "換": {"von", "van", "fuan"},
    "官": {"gon", "guan", "guon"},
    "管": {"gon", "guan", "guon"},
    "館": {"gon", "guan", "guon"},
    "碗": {"von", "van", "vuan"},
    "寬": {"kon", "fan", "kuan"},
    "半": {"ban", "bon"},
    "盤": {"pan", "pon"},
    "滿": {"man", "mon"},
    "門": {"mun", "men"},
    "問": {"mun", "men"},
    "分": {"fun", "bun", "bin"},
    "婚": {"fun", "bun"},
    "粉": {"fun", "bun"},
    "本": {"bun", "bon"},
    "盆": {"pun", "pon"},
    "心": {"sim", "sum"},
    "深": {"chim", "shim", "chum"},
    "今": {"gim", "gin"},
    "金": {"gim", "gin"},
    "音": {"im", "in"},
    "陰": {"im", "in"},
    "飲": {"im", "in", "ngim"},
    "品": {"pin", "pien"},
    "民": {"min", "mien"},
    "貧": {"pin", "pien"},
    "進": {"zin", "zien"},
    "親": {"cin", "cien"},
    "信": {"sin", "sien"},
    "新": {"sin", "sien"},
    "辛": {"sin", "sien"},
    "身": {"shin", "shen"},
    "神": {"shin", "shen"},
    "真": {"zhin", "zhen"},
    "成": {"shing", "shang", "shen"},
    "生": {"sang", "seng", "shen", "shang"},
    "正": {"zhin", "zhang", "zheng", "zhan"},
    "平": {"pin", "piang", "ping"},
    "明": {"min", "miang", "ming", "men"},
    "名": {"miang", "min", "ming"},
    "命": {"miang", "min", "ming"},
    "病": {"piang", "bin", "bing"},
    "定": {"tin", "tiang", "ding"},
    "聽": {"tang", "tiang", "tin"},
    "頂": {"dang", "diang", "ding"},
    "星": {"sen", "sin", "seng"},
    "性": {"sin", "sen", "sing"},
    "醒": {"siang", "seng", "sin"},
    "青": {"ciang", "ceng", "cin"},
    "清": {"cin", "ciang", "ceng"},
    "情": {"cin", "ciang", "ceng"},
    "精": {"zin", "ziang", "zeng"},
    "經": {"gin", "giang", "geng"},
    "輕": {"kiang", "keng", "kin"},
    "請": {"ciang", "ceng", "cin"},
    "應": {"in", "en", "ing"},
    "影": {"iang", "ieng", "in"},
    "聲": {"shang", "sheng", "shin"},
    "城": {"shang", "sheng", "shin"},
    "石": {"shag", "sheg", "shid"},
    "赤": {"chag", "cheg", "chid"},
    "白": {"pag", "peg", "bag"},
    "百": {"bag", "beg", "pag"},
    "伯": {"bag", "beg", "pag"},
    "八": {"bad", "bed"},
    "客": {"hag", "keg", "kag"},
    "色": {"sed", "seg", "sied"},
    "格": {"gag", "geg", "ged"},
    "革": {"gag", "geg", "ged"},
    "得": {"ded", "deg", "de"},
    "德": {"ded", "deg"},
    "北": {"bed", "beg"},
    "黑": {"hed", "heg"},
    "國": {"gued", "guog", "gog"},
    "或": {"fed", "feg", "gued"},
    "麥": {"mag", "meg"},
    "脈": {"mag", "meg"},
    "宅": {"cag", "zhe", "ceg"},
    "則": {"zed", "zeg"},
    "賊": {"ced", "ceg", "cig"},
    "塞": {"sed", "seg", "sai"},
    "勒": {"led", "leg"},
    "特": {"ted", "teg"},
    "設": {"shed", "shod", "shad"},
    "說": {"shod", "sod", "suod"},
    "舌": {"shed", "shad", "shied"},
    "熱": {"ngied", "ngiad", "nied"},
    "鐵": {"tied", "tiad", "ted"},
    "切": {"cied", "ciad", "ced"},
    "節": {"zied", "ziad", "zed"},
    "接": {"ziab", "zieb", "zab"},
    "業": {"ngiab", "ngieb", "niab"},
    "法": {"fab", "fad"},
    "發": {"fad", "fag", "bod"},
    "活": {"fad", "fod", "guod"},
    "八": {"bad", "bed"},
    "殺": {"sad", "shad"},
    "察": {"cad", "chad"},
    "扎": {"zad", "zhad"},
    "插": {"cab", "chab"},
    "臘": {"lab", "liab"},
    "納": {"nab", "nad"},
    "十": {"shib", "shid"},
    "執": {"zhib", "zhid"},
    "立": {"lib", "lid"},
    "力": {"lid", "lig", "li"},
    "食": {"shid", "shig", "sii"},
    "日": {"ngid", "nid", "ngig"},
    "筆": {"bid", "big"},
    "必": {"bid", "big"},
    "七": {"cid", "cig"},
    "一": {"id", "ig", "yid"},
    "失": {"shid", "shig"},
    "室": {"shid", "shig"},
    "實": {"shid", "shig"},
    "質": {"zhid", "zhig"},
    "吉": {"gid", "gig"},
    "急": {"gib", "gid"},
    "給": {"gib", "gid"},
    "吸": {"kib", "hid"},
    "習": {"sib", "sid"},
    "集": {"sib", "zib"},
    "入": {"ngib", "nib", "ngid"},
    "及": {"kib", "gib"},
    "邑": {"ib", "id"},
    "億": {"id", "ig"},
    "益": {"id", "ig"},
    "易": {"i", "id", "ig"},
    "亦": {"id", "ig"},
    "腳": {"giog", "giag"},
    "略": {"liog", "liag"},
    "藥": {"iog", "iag"},
    "若": {"ngiog", "iog", "ngiag"},
    "弱": {"ngiog", "iog", "ngiag"},
    "學": {"hog", "hag"},
    "覺": {"gog", "giau", "gag"},
    "角": {"gog", "gag"},
    "作": {"zog", "zag"},
    "各": {"gog", "gag"},
    "落": {"log", "lag"},
    "樂": {"log", "ngog"},
    "惡": {"og", "vug"},
    "國": {"gued", "guog", "gog"},
    "或": {"fed", "feg", "guog"},
    "屋": {"vug", "ug"},
    "木": {"mug", "mog"},
    "目": {"mug", "mog"},
    "六": {"liug", "liog"},
    "足": {"ziug", "ziog"},
    "族": {"cug", "zug"},
    "俗": {"siug", "siog"},
    "續": {"siug", "siog"},
    "竹": {"zhug", "zhog"},
    "祝": {"zhug", "zhog"},
    "福": {"fug", "fog"},
    "服": {"fug", "fog"},
    "復": {"fug", "fog"},
    "讀": {"tug", "tog"},
    "獨": {"tug", "tog"},
    "毒": {"tug", "tog"},
    "熟": {"shug", "shog"},
    "肉": {"ngiug", "niug", "ngiog"},
    "玉": {"ngiug", "niug", "ngiog"},
    "曲": {"kiug", "kiog"},
    "局": {"kiug", "kiog"},
    "菊": {"giug", "giog"},
}.items():
    MAC_AUTH_WHITELIST.setdefault(k, set()).update(vals)

MAC_DIALECT_RIME = pm.MAC_CLOSE_RIME | {
    ("en", "an"), ("an", "en"),
    ("ed", "ad"), ("ad", "ed"),
    ("ien", "ian"), ("ian", "ien"),
    ("ied", "iad"), ("iad", "ied"),
    ("em", "am"), ("am", "em"),
    ("eb", "ab"), ("ab", "eb"),
    ("eng", "ang"), ("ang", "eng"),
    ("eg", "ag"), ("ag", "eg"),
    ("eu", "iu"), ("iu", "eu"),
    ("eu", "ieu"), ("ieu", "eu"),
    ("id", "ib"), ("ib", "id"),
    ("in", "im"), ("im", "in"),
    ("ed", "eg"), ("eg", "ed"),
    ("od", "og"), ("og", "od"),
    ("on", "ong"), ("ong", "on"),
    ("un", "ung"), ("ung", "un"),
    ("i", "ii"), ("ii", "i"),
    ("u", "ii"), ("ii", "u"),
}


def build_mac_lexicon(tsv1926_path: Path, core_chars_path: Path) -> tuple[dict[str, set[str]], dict[str, list[str]]]:
    base_map: dict[str, set[str]] = defaultdict(set)
    base_to_chars: dict[str, list[str]] = defaultdict(list)

    def add_entry(ch: str, base: str) -> None:
        if not ch or not base:
            return
        if base not in base_map[ch]:
            base_map[ch].add(base)
            base_to_chars[base].append(ch)

    for ch, bases in MAC_AUTH_WHITELIST.items():
        for b in bases:
            add_entry(ch, b)

    if tsv1926_path.exists():
        for line in tsv1926_path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            ch, ipa = parts[0].strip(), parts[1].strip()
            hpp = pr.ipa_1926_to_hpp(ipa)
            if hpp:
                b, _ = pr._split_hpp_bt(hpp)
                add_entry(ch, b)

    core_chars = json.loads(core_chars_path.read_text(encoding="utf-8"))
    for ch, rec in core_chars.items():
        for dia in ("meixian", "huiyang", "hongkong", "sixian", "hailu"):
            for raw in rec.get("r", {}).get(dia, []):
                raw_clean = re.sub(r"\*.*$", "", raw)
                b, _ = pr._split_hpp_bt(raw_clean)
                add_entry(ch, b)

    return base_map, base_to_chars


def is_mac_compatible(ch: str, hpp_base: str, base_map: dict[str, set[str]]) -> bool:
    known = base_map.get(ch)
    if not known:
        return True
    if hpp_base in known:
        return True
    r_on, r_rm = pr._hpp_onset_rime(hpp_base)
    r_co = pr._hpp_coda_key(hpp_base)
    for kb in known:
        if pm._is_close_mac_base(hpp_base, kb, is_headword=False):
            return True
        k_on, k_rm = pr._hpp_onset_rime(kb)
        if r_on == k_on and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in MAC_DIALECT_RIME
        ):
            return True
        if pr.PAL_PAIR.get(r_on) == k_on and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in MAC_DIALECT_RIME
        ):
            return True
        if {r_on, k_on} <= {"ng", "n", ""} and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in MAC_DIALECT_RIME
        ):
            return True
        if {r_on, k_on} <= {"f", "v", "h"} and (r_rm == k_rm or (r_rm, k_rm) in MAC_DIALECT_RIME):
            return True
        if pr.ASP_PAIR.get(r_on) == k_on and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in MAC_DIALECT_RIME
        ):
            return True
        if {r_on, k_on} <= {"l", "n"} and pr._hpp_coda_key(kb) == r_co and r_rm == k_rm:
            return True
        if r_on == k_on and pr._hpp_coda_key(kb) == r_co and {r_rm[:1], k_rm[:1]} <= {"u", "o"}:
            return True
    return False


def is_truncated_en_gloss(g: str) -> bool:
    s = g.strip()
    if not s:
        return True
    if len(s) <= 2:
        return True
    if s.endswith("-") and not s.endswith("--") and not s.endswith("—"):
        return True
    if re.search(r"\bdo\.(?:\s|$|[;,.)])", s, re.I) and s.lower().startswith("do."):
        return True
    if s.count("(") > s.count(")"):
        return True
    if s.startswith("[") or "| " in s or "丨" in s or "|" in s:
        return True
    if re.search(r",\s*(?:and|or)\s*$", s, re.I):
        return True
    return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--headwords", type=Path, required=True)
    ap.add_argument("--subentries", type=Path, required=True)
    ap.add_argument("--tsv1926", type=Path, default=pm.DEFAULT_TSV_1926)
    ap.add_argument("--core-chars", type=Path, default=pm.DEFAULT_CORE_CHARS)
    ap.add_argument("--export-queues", action="store_true")
    ap.add_argument("--dsh-queue", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_dsh/rescue_queue.jsonl"))
    ap.add_argument("--lowfreq-queue", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_lowfreq_ocr.jsonl"))
    ap.add_argument("--top-k", type=int, default=65)
    ap.add_argument("--skip-chars-file", type=Path, default=None)
    args = ap.parse_args()

    base_map, base_to_chars = build_mac_lexicon(args.tsv1926, args.core_chars)
    # Build tight Jiaying-only map for headword mismatch check
    tight_map, _ = ar.build_lexicon(args.tsv1926, args.core_chars)
    b = json.loads(gzip.decompress(args.bundle.read_bytes()).decode("utf-8"))
    es: dict[str, list[dict[str, Any]]] = b["entries"]

    hw_line: dict[tuple[str, int | None], int] = {}
    hw_id_line: dict[str, int] = {}
    for ln in args.headwords.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        obj = json.loads(ln)
        lno = int(obj["line"])
        hw_line.setdefault((str(obj["char"]), obj.get("book_page")), lno)
        hw_id_line[str(obj["id"])] = lno

    sub_line: dict[tuple[str, str], tuple[int, int | None, int]] = {}
    for ln in args.subentries.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        obj = json.loads(ln)
        if obj.get("hak_expanded"):
            k = (str(obj["hak_expanded"]), str(obj["gloss_raw"])[:40])
            lno = int(obj.get("line") or hw_id_line.get(str(obj.get("headword_id", "")), 0))
            if lno:
                sub_line.setdefault(k, (lno, obj.get("book_page"), int(obj["scan"])))

    pair_counts: Counter[tuple[str, str]] = Counter()
    pair_samples: dict[tuple[str, str], list[str]] = defaultdict(list)
    item_mismatches: list[dict[str, Any]] = []
    dmg_queue: list[dict[str, Any]] = []
    seen_dmg_keys: set[tuple[str, int, str, int]] = set()
    hw_mismatch_cnt = 0

    def maybe_add_dmg(title: str, si: int, skind: str, idx: int, h: str, r: str, hpp: str, g: str, pg: int | None, reason: str) -> None:
        key = (title, si, skind, idx)
        if key in seen_dmg_keys:
            return
        seen_dmg_keys.add(key)
        line_no = None
        scan_no = None
        if skind == "sense" and len(title) == 1:
            line_no = hw_line.get((title, pg))
        else:
            hit = sub_line.get((h, g[:40]))
            if hit:
                line_no, _, scan_no = hit
            elif len(title) == 1:
                line_no = hw_line.get((title, pg))
        dmg_queue.append({
            "key": f"{title}|{si}|{skind}|{idx}",
            "title": title,
            "sense_idx": si,
            "sub_kind": skind,
            "sub_idx": idx,
            "h": h,
            "r": r,
            "hpp": hpp,
            "g": g,
            "book_page": pg,
            "scan": scan_no,
            "line": line_no,
            "reason": reason,
        })

    for title, senses in es.items():
        for si, s in enumerate(senses):
            pg = s.get("p")
            items: list[tuple[str, int, str, str, str, str]] = []
            if len(title) >= 2:
                items.append(("sense", 0, title, str(s.get("r", "")), str(s.get("hpp", "")), str(s.get("g", ""))))
            else:
                g_hw = str(s.get("g", ""))
                r_hw = str(s.get("r", ""))
                hpp_hw = str(s.get("hpp", ""))
                if is_truncated_en_gloss(g_hw):
                    maybe_add_dmg(title, si, "sense", 0, title, r_hw, hpp_hw, g_hw, pg, "trunc_or_pipe_hw")
                # Check if single-char headword reading totally contradicts known lexicon (likely OCR headword typo like 毒/Ai, 鶴/Am!)
                if hpp_hw:
                    alt_bases = [pr._split_hpp_bt(a.strip())[0] for a in hpp_hw.split("/") if a.strip()]
                    if alt_bases and not any(is_mac_compatible(title, ab, base_map) for ab in alt_bases):
                        hw_mismatch_cnt += 1
                        # Only add to dsh rescue if tight_map also rejects (avoid flagging valid rare Hakka dialect reads)
                        if title in tight_map and len(tight_map[title]) <= 2:
                            maybe_add_dmg(title, si, "sense", 0, title, r_hw, hpp_hw, g_hw, pg, "hw_char_ocr_suspect")

            for ei, e in enumerate(s.get("ex") or []):
                items.append(("ex", ei, str(e.get("h", "")), str(e.get("r", "")), str(e.get("hpp", "")), str(e.get("g", ""))))

            for skind, idx, h, r, hpp, g in items:
                if is_truncated_en_gloss(g) or "|" in r or "丨" in r or "|" in h or "丨" in h:
                    maybe_add_dmg(title, si, skind, idx, h, r, hpp, g, pg, "trunc_or_pipe")
                chars = pr.HAN_RE.findall(h)
                if not hpp or not chars:
                    continue
                syls = [x for x in hpp.split("/")[0].strip().split() if x]
                if len(chars) != len(syls):
                    continue
                bad_pos: list[dict[str, Any]] = []
                for pos, (ch, sy) in enumerate(zip(chars, syls)):
                    sb, _ = pr._split_hpp_bt(sy)
                    if not is_mac_compatible(ch, sb, base_map):
                        pair_counts[(ch, sb)] += 1
                        if len(pair_samples[(ch, sb)]) < 4:
                            pair_samples[(ch, sb)].append(f"{h} ({hpp}) [{g[:35]}]")
                        bad_pos.append({"pos": pos, "ch": ch, "syl": sy, "cands": base_to_chars.get(sb, [])[:8]})
                if bad_pos:
                    item_mismatches.append({
                        "key": f"{title}|{si}|{skind}|{idx}",
                        "title": title,
                        "sense_idx": si,
                        "sub_kind": skind,
                        "sub_idx": idx,
                        "h": h,
                        "r": r,
                        "hpp": hpp,
                        "g": g,
                        "p": pg,
                        "bad_pos": bad_pos,
                    })

    skip_chars: set[str] = set()
    if args.skip_chars_file and args.skip_chars_file.exists():
        skip_chars = {c.strip() for c in args.skip_chars_file.read_text(encoding="utf-8").splitlines() if c.strip()}

    print(f"Total entries={len(es):,}")
    print(f"Total aligned Hanzi/syllable mismatches: {len(item_mismatches):,} items across {len(pair_counts):,} (char, base) pairs")
    print(f"Single-char headwords incompatible with full Hakka lexicon: {hw_mismatch_cnt:,}")
    print(f"Layer 3A rescue queue candidates: {len(dmg_queue):,} (by reason: {dict(Counter(x['reason'] for x in dmg_queue))})")
    print(f"\nTop {args.top_k} (char, hpp_base) mismatches:")
    for (ch, sb), cnt in pair_counts.most_common(args.top_k):
        cands = base_to_chars.get(sb, [])[:6]
        samp = "; ".join(pair_samples[(ch, sb)][:2])
        print(f"  {ch}/{sb:<6} count={cnt:<4} cands={''.join(cands):<8} | {samp}")

    if args.export_queues:
        args.dsh_queue.parent.mkdir(parents=True, exist_ok=True)
        with args.dsh_queue.open("w", encoding="utf-8") as fout:
            for rec in dmg_queue:
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
        lowfreq = [
            it for it in item_mismatches
            if any(bp["ch"] not in skip_chars for bp in it["bad_pos"])
        ]
        # Deduplicate identical (h, g[:40]) to avoid wasting LLM calls on repeated subentry+compound pairs
        seen_hg: set[tuple[str, str]] = set()
        lowfreq_dedup = []
        for it in lowfreq:
            hk = (it["h"], it["g"][:40])
            if hk in seen_hg:
                continue
            seen_hg.add(hk)
            lowfreq_dedup.append(it)
        args.lowfreq_queue.parent.mkdir(parents=True, exist_ok=True)
        with args.lowfreq_queue.open("w", encoding="utf-8") as fout:
            for rec in lowfreq_dedup:
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"\nExported dsh queue ({len(dmg_queue):,}) -> {args.dsh_queue}")
        print(f"Exported lowfreq OCR queue ({len(lowfreq_dedup):,} deduped from {len(lowfreq):,}) -> {args.lowfreq_queue}")


if __name__ == "__main__":
    main()
