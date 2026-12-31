#!/usr/bin/env python3
"""Deterministic parser and release-bundle exporter for D. MacIver (1926, rev. M. C. MacKenzie),
A Chinese-English Dictionary: Hakka-Dialect (客英大辭典).

Outputs (into --out-dir):
  - headwords.jsonl
  - subentries.jsonl
  - ocr_issues.jsonl / ocr_issues.jsonl.gz
  - maciver1926.json.gz
  - diagnostic_report.md
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import parse_rey1926 as pr  # noqa: E402

DEFAULT_MD = Path(
    "/Users/trenton/Projects/Hagngi-Data/sources/pdf/A Chinese-English dictionary Hakka Dialect（客英词典）.1906.md"
)
DEFAULT_TSV_1926 = Path("/Users/trenton/Projects/Hagngi-Data/web/mcpdict/data/1926綜合.tsv")
DEFAULT_CORE_CHARS = Path("/Users/trenton/Projects/OpenHakka-web/public/data/core_chars.json")
DEFAULT_OH_DIR = Path("/Users/trenton/Projects/OpenHakka-web/public/data")

HAN_CLS = pr.HAN_CHAR_CLS
HAN_RE = pr.HAN_RE
SINGLE_HAN_RE = re.compile(f"^[{HAN_CLS}]$")
IDS_CHARS = set("⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻")

SCAN_RE = re.compile(r"<!--\s*scan\s+(\d+)\s*-->")
PAGE_PAREN_RE = re.compile(r"^\(\s*(\d{1,4})\s*\)\s*$")
CAP_HEADER_TOKEN_RE = re.compile(r"^[A-ZÂÀÁÄÉÈÊËÍÌÎÏÓÒÔÖÚÙÛÜ'’\-]+\.?$")
SECTION_SYL_RE = re.compile(
    r"^[A-ZÂÀÁÄÉÈÊËÍÌÎÏÓÒÔÖÚÙÛÜ][a-zâàáäéèêëíìîïóòôöúùûüṳṲńǹṅňm̂n̂'’\-]{0,11}\.?$"
)

LATIN_LET = r"A-Za-zÂÀÁÄÃĀĂÉÈÊËĒĔÍÌÎÏĪĬÓÒÔÖÕŌŎÚÙÛÜŪŬâàáäãāăéèêëēĕíìîïīĭóòôöõōŏúùûüūŭṳṲńǹṅňmM̂m̂nN̂n̂êếềểễệốồổỗộảẩẳẻểỉỏổởủửỳỵụạịọẹ'’\u0300-\u036f"
MAC_HW_RE = re.compile(
    rf"^[•\*·\s]*([{HAN_CLS}])\s*([{LATIN_LET}]{{1,12}})(?:\s*([.,:])\s*|\s+|$)(.*)$"
)
# Also handle brace multi-reading headword: `怔 {Chin. / Chìn. Restless, afraid.` or `正 { Chàng.`
MAC_HW_BRACE_INLINE_RE = re.compile(
    rf"^\s*([{HAN_CLS}])\s*\{{\s*([{LATIN_LET}]+)\.?\s*[/,;]\s*([{LATIN_LET}]+)\.?\s*(.*)$"
)
MAC_HW_BRACE_OPEN_RE = re.compile(
    rf"^\s*([{HAN_CLS}])\s*\{{\s*([{LATIN_LET}]+)\.?\s*$"
)
MAC_HW_BRACE_CLOSE_RE = re.compile(
    rf"^\s*([{LATIN_LET}]+)\.?\s*\}}\s*(.*)$"
)
MAC_IDS_HW_RE = re.compile(
    rf"^[•\*·\s]*([⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻][{HAN_CLS}\u2ff0-\u2ffb]{{1,4}})\s*([{LATIN_LET}]{{1,12}})\.\s*(.*)$"
)
# Capitalized rom-only headword (missing Hanzi or colloquial tone entry): `Â. To strive with.`
MAC_ROM_HW_RE = re.compile(
    rf"^([{LATIN_LET}]{{1,10}})\.\s+(.*)$"
)
# Missing-rom headword line (`白 White, hoary.`) — validated conservatively against
# the current single-syllable section reading before use.
MAC_MISSING_ROM_RE = re.compile(
    rf"^([{HAN_CLS}])\s+([A-Z][A-Za-z'’\-]{{0,30}})(.*)$"
)
MAC_ALT_CONN_RE = re.compile(r"^(?:and|or|also|read)(?:\s+read\b)?\s+(.+)$", re.I)
# Also-read extractor inside headword gloss
ALSO_READ_RE = re.compile(
    r"\bAlso\s+(?:read|pronounced)\s+([A-ZÂÀÁÄÃĀĂÉÈÊËÍÌÎÏÓÒÔÖÕŌŎÚÙÛÜ][^.;,()]+)"
    r"|\bAlso\s+([A-ZÂÀÁÄÃĀĂÉÈÊËÍÌÎÏÓÒÔÖÕŌŎÚÙÛÜ][a-zâàáäãāăéèêëíìîïóòôöõōŏúùûüṳṲńǹṅň\u0300-\u036f'’]+)\.",
)
DO_HEAD_RE = re.compile(r"^do\.?(?=\s|$|[;,.)(—–])", re.I)
REGION_TAG_RE = re.compile(r"\(\s*[CKFM]\.\s*\)")

# Stopwords to guard against accidentally mistaking English prose for romanization
ENGLISH_FIRST_WORDS = {
    "a", "an", "the", "to", "of", "in", "on", "at", "by", "for", "with", "from",
    "and", "or", "but", "not", "no", "is", "are", "was", "were", "be", "been",
    "as", "if", "so", "he", "she", "it", "they", "we", "you", "his", "her",
    "its", "our", "your", "their", "this", "that", "these", "those", "very",
    "same", "see", "used", "also", "lit", "said", "one", "two", "all", "more",
    "much", "many", "some", "any", "when", "where", "which", "who", "what",
    "how", "why", "do", "does", "did", "have", "has", "had", "can", "may",
    "will", "would", "shall", "should", "make", "made", "take", "give", "go",
    "put", "get", "set", "cut", "eat", "come", "keep", "hold", "turn", "bring",
    "call", "name", "kind", "sort", "form", "part", "time", "place", "way",
    "man", "men", "woman", "child", "people", "water", "fire", "earth", "wind",
    "good", "bad", "great", "small", "old", "new", "long", "short", "high", "low",
    "full", "empty", "soft", "hard", "black", "white", "red", "blue", "yellow",
    "green", "dark", "light", "heavy", "sound", "word", "term", "sign", "mark",
    "cf", "e.g", "i.e", "etc", "fig", "v", "n", "adj", "adv", "prep", "conj",
    "pron", "comp", "super", "pl", "sing", "orig", "prob", "esp", "usu", "obs",
    "col", "colloq", "lit.", "rad", "radical",
}

MAC_PLAIN_MAP = str.maketrans({
    "’": "'",
    "‘": "'",
    "ſ": "s",
    "ı": "i",
    "þ": "p",
    "ð": "d",
    "ŋ": "ng",
    "ń": "n",
    "ǹ": "n",
    "ṅ": "n",
    "ň": "n",
    "ñ": "n",
    "ṳ": "u",
    "Ṳ": "u",
    "ɯ": "u",
})

# Valid H++ tones
VALID_HPP_TONES = {"1", "2", "3", "5", "6", "7", "8"}

# MacIver OCR syllable normalization (for H++ conversion only; `r` stays authentic)
OCR_MAC_EXACT: dict[str, str] = {
    "ths": "tsh",
    "m̃": "m",
    "mg": "m",
    "ng̀": "ng",
    "n̂g": "ng",
}

# Exact diacritic extraction for MacIver 1926 p. viii:
#   Fu (1), Fû (2), Fá (3), Fù (5), Fúk (8), Fuk (7)
MAC_TONE_MARKS_PRIORITY = (
    "\u0302",  # circumflex -> 2 (open) / 8 (checked)
    "\u030c",  # caron (OCR for circumflex) -> 2 / 8
    "\u0301",  # acute -> 3 (open) / 8 (checked)
    "\u030d",  # vertical line above (proper upper-entering mark) -> 8 (checked)
    "\u0300",  # grave -> 5 (open) / 8 (checked)
    "\u0309",  # hook above (OCR for acute/grave) -> 3 (open)
    "\u0306",  # breve -> 8 (checked) / 1
    "\u0304",  # macron (often OCR for circumflex on a/e/i/o/u) -> leave tone 1 then lexicon snaps!
)


def _strip_accents_keep_u_dier(s: str) -> str:
    nfd = unicodedata.normalize("NFD", s)
    out: list[str] = []
    for ch in nfd:
        if unicodedata.category(ch) == "Mn":
            if ch == "\u0324":  # combining diaeresis below (ṳ)
                out.append(ch)
            continue
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out))


def _extract_mac_marks(raw: str) -> list[str]:
    s = raw.replace("’", "'").replace("‘", "'").lower()
    nfd = unicodedata.normalize("NFD", s)
    marks: list[str] = []
    prev_base = ""
    for ch in nfd:
        cat = unicodedata.category(ch)
        if cat == "Mn":
            if ch == "\u0324":  # diaeresis below marks apical vowel ṳ, not tone
                continue
            if prev_base in {"a", "e", "i", "o", "u", "n", "m", "y"}:
                marks.append(ch)
        else:
            prev_base = ch
    return marks


def maciver_syl_to_hpp_rule(syl: str) -> tuple[str, str]:
    """Convert one MacIver (1926) syllable to (hpp_base, tone)."""
    clean = syl.strip(".,;:·•—–()[]\"?!«»*`' ")
    if not clean:
        return "", ""
    # Strip trailing punctuation/digits from OCR noise
    clean = re.sub(r"[0-9]+$", "", clean)
    if not clean:
        return "", ""

    marks = _extract_mac_marks(clean)
    low_keep_u = _strip_accents_keep_u_dier(clean.lower())
    # Detect apical vowel marker `ṳ` (`u\u0324`) before stripping
    has_apical_u = "u\u0324" in unicodedata.normalize("NFD", low_keep_u) or "ṳ" in clean.lower()

    plain = pr.strip_diacritics(clean).lower().translate(MAC_PLAIN_MAP)
    plain = plain.replace("·", "").replace("-", "").replace(".", "")
    # Normalize apostrophe-aspirate OCR variants (`ts'` -> `tsh`, `ch'` -> `chh`, `p'`/`t'`/`k'`)
    plain = plain.replace("tch'", "chh").replace("tch", "ch")
    plain = plain.replace("tsh'", "tsh").replace("ts'", "tsh").replace("ths", "tsh")
    plain = plain.replace("ch'", "chh").replace("ph'", "ph").replace("th'", "th").replace("kh'", "kh")
    plain = plain.replace("p'", "ph").replace("t'", "th").replace("k'", "kh")
    plain = re.sub(r"[^a-z]", "", plain)
    if not plain:
        return "", ""

    if plain in {"m", "mg"}:
        base = "m"
    elif plain == "ng":
        base = "ng"
    elif has_apical_u and plain in {"tsu", "ts", "tz", "tzu"}:
        base = "zii"
    elif has_apical_u and plain in {"tshu", "tsh", "tszu"}:
        base = "cii"
    elif has_apical_u and plain in {"su", "s", "sz"}:
        base = "sii"
    elif has_apical_u and plain in {"chu", "ch"}:
        base = "zhii"
    elif has_apical_u and plain in {"chhu", "chh"}:
        base = "chii"
    elif has_apical_u and plain in {"shu", "sh"}:
        base = "shii"
    elif plain in {"tsz", "tszz"}:
        base = "zii"
    elif plain in {"tshz", "thsz"}:
        base = "cii"
    elif plain in {"sz"}:
        base = "sii"
    elif plain in {"chz"}:
        base = "zhii"
    elif plain in {"chhz"}:
        base = "chii"
    elif plain in {"shz"}:
        base = "shii"
    else:
        onset_rules = (
            ("chh", "ch"),
            ("ch", "zh"),
            ("tsh", "c"),
            ("ts", "z"),
            ("tz", "z"),
            ("sh", "sh"),
            ("s", "s"),
            ("khw", "ku"),
            ("kw", "gu"),
            ("kh", "k"),
            ("k", "g"),
            ("ph", "p"),
            ("p", "b"),
            ("th", "t"),
            ("t", "d"),
            ("ngw", "ngu"),
            ("ng", "ng"),
            ("ny", "ny"),
            ("y", "y"),
            ("w", "v"),
            ("v", "v"),
            ("f", "f"),
            ("h", "h"),
            ("l", "l"),
            ("m", "m"),
            ("n", "n"),
        )
        onset = ""
        rem = plain
        for src_on, dst_on in onset_rules:
            if plain.startswith(src_on):
                onset = dst_on
                rem = plain[len(src_on):]
                break

        if onset == "ny":
            onset = "ng"
            if not rem:
                rem = "i"
            elif not rem.startswith("i"):
                rem = "i" + rem
        elif onset == "y":
            onset = ""
            if not rem:
                rem = "i"
            elif not rem.startswith("i"):
                rem = "i" + rem
        elif onset in {"ku", "gu", "ngu"}:
            # Split medial `u` back into rime for consistent coda/rime handling
            # (`kwui`/`khwui`/`ngwui`: rem already starts with `u`, avoid `uui`)
            if not rem.startswith("u"):
                rem = "u" + rem
            onset = onset[:-1]

        # Normalize OCR/older spellings in rime
        rem = rem.replace("eou", "eu").replace("iou", "iu").replace("ao", "au")
        rem = rem.replace("oo", "u")
        if onset in {"z", "c", "s", "zh", "ch", "sh"} and rem == "u" and has_apical_u:
            rem = "ii"
        elif rem == "z":
            rem = "ii"
        # Collapse leading double ii except exact apical `ii`
        if rem != "ii":
            rem = re.sub(r"^ii+", "i", rem)
        if rem.endswith("c"):
            rem = rem[:-1] + "g"
        elif rem.endswith("p"):
            rem = rem[:-1] + "b"
        elif rem.endswith("t"):
            rem = rem[:-1] + "d"
        elif rem.endswith("k"):
            rem = rem[:-1] + "g"
        # `nyieu` / `ngieu` -> `ngiu`? Keep rule faithful; lexicon snaps close variants
        base = onset + rem

    # Validate coda & map MacIver p. viii tones:
    #   Open/nasal: unmarked=1, ^=2, ´=3, `=5
    #   Checked (-b/-d/-g): unmarked=7, ´/vertical/`/^/breve=8
    is_checked = base.endswith(("b", "d")) or (base.endswith("g") and not base.endswith("ng"))
    if is_checked:
        if any(m in {"\u0301", "\u030d", "\u0300", "\u0302", "\u030c", "\u0306", "\u0309"} for m in marks):
            tone = "8"
        else:
            tone = "7"
    else:
        primary = next((m for m in marks if m in MAC_TONE_MARKS_PRIORITY), "")
        if primary in {"\u0302", "\u030c"}:
            tone = "2"
        elif primary in {"\u0301", "\u0309"}:
            tone = "3"
        elif primary == "\u0300":
            tone = "5"
        else:
            tone = "1"
    return base, tone


# MacIver <-> 1926綜合.tsv / Meixian orthographic equivalences
MAC_CLOSE_RIME = pr.CLOSE_RIME_EQUIV | {
    ("au", "o"), ("o", "au"),
    ("en", "ien"), ("ien", "en"),
    ("et", "iet"), ("iet", "et"),
    ("ed", "ied"), ("ied", "ed"),
    ("eg", "iag"), ("iag", "eg"),
    ("iu", "ieu"), ("ieu", "iu"),
    ("iun", "ien"), ("ien", "iun"),
    ("u", "eu"), ("eu", "u"),
    ("oi", "e"), ("e", "oi"),
    ("on", "an"), ("an", "on"),
    ("ui", "i"), ("i", "ui"),
    ("in", "en"), ("en", "in"),
    ("id", "ed"), ("ed", "id"),
    ("ii", "u"), ("u", "ii"),
    ("ii", "i"), ("i", "ii"),
    ("ai", "oi"), ("oi", "ai"),
    ("a", "ia"), ("ia", "a"),
    ("am", "iam"), ("iam", "am"),
    ("an", "ian"), ("ian", "an"),
    ("ang", "iang"), ("iang", "ang"),
    ("ab", "iab"), ("iab", "ab"),
    ("ad", "iad"), ("iad", "ad"),
    ("ag", "iag"), ("iag", "ag"),
    ("au", "iau"), ("iau", "au"),
    ("ung", "ong"), ("ong", "ung"),
    ("ug", "og"), ("og", "ug"),
    ("un", "on"), ("on", "un"),
    ("ud", "od"), ("od", "ud"),
    ("uon", "on"), ("on", "uon"),
    ("uod", "od"), ("od", "uod"),
    ("uang", "ong"), ("ong", "uang"),
    ("uan", "on"), ("on", "uan"),
    ("uang", "uong"), ("uong", "uang"),
    ("iung", "iong"), ("iong", "iung"),
    ("iug", "iog"), ("iog", "iug"),
    ("iang", "iong"), ("iong", "iang"),
}


def _is_close_mac_base(rule_base: str, cand_base: str, is_headword: bool) -> bool:
    if pr._hpp_coda_key(rule_base) != pr._hpp_coda_key(cand_base):
        return False
    r_on, r_rm = pr._hpp_onset_rime(rule_base)
    c_on, c_rm = pr._hpp_onset_rime(cand_base)
    if r_on == c_on and (r_rm, c_rm) in MAC_CLOSE_RIME:
        return True
    if r_on == c_on and r_on in {"ng", "n"} and r_rm == c_rm:
        return True
    if {r_on, c_on} == {"ng", "n"} and r_rm == c_rm:
        return True
    if {r_on, c_on} == {"ng", ""} and r_rm == c_rm and r_rm.startswith("i"):
        return True
    if pr.PAL_PAIR.get(r_on) == c_on and (r_rm == c_rm or (r_rm, c_rm) in MAC_CLOSE_RIME):
        return True
    if not is_headword and pr.ASP_PAIR.get(r_on) == c_on and r_rm == c_rm:
        return True
    return False


# Strict H++ syllable validator matching `@hakkacl/hakka`
_VALID_HKK_ONSETS = (
    "ng", "zh", "ch", "sh", "b", "p", "d", "t", "g", "k", "z", "c", "s",
    "f", "v", "h", "l", "m", "n", "",
)
_VALID_HKK_RIMES = {
    "a", "e", "i", "o", "u", "ii",
    "ai", "au", "eu", "ia", "ie", "io", "iu", "oi", "ua", "ue", "ui", "uo",
    "iau", "ieu", "uai", "uoi",
    "am", "an", "ang", "em", "en", "eng", "im", "in", "ing", "om", "on", "ong", "un", "ung",
    "iam", "ian", "iang", "iem", "ien", "ieng", "iom", "ion", "iong", "ium", "iun", "iung",
    "eang", "eong", "iai", "ioi", "iui",
    "uam", "uan", "uang", "uen", "uon", "uong",
    "ab", "ad", "ag", "eb", "ed", "eg", "ib", "id", "ig", "ob", "od", "og", "ub", "ud", "ug",
    "iab", "iad", "iag", "ieb", "ied", "ieg", "iob", "iod", "iog", "iub", "iud", "iug",
    "uab", "uad", "uag", "ued", "uod", "uog",
}


def is_valid_hpp_syl(syl: str) -> bool:
    """Quick structural sanity check before full Node `@hakkacl/hakka` verification."""
    m = re.match(r"^([a-z]+)([1235678])$", syl)
    if not m:
        return False
    body, tone = m.group(1), m.group(2)
    if body in {"m", "ng"}:
        return tone in {"1", "2", "3", "5", "6"}
    is_chk = body.endswith(("b", "d")) or (body.endswith("g") and not body.endswith("ng"))
    if is_chk != (tone in {"7", "8"}):
        return False
    for on in _VALID_HKK_ONSETS:
        if body.startswith(on):
            rm = body[len(on):]
            if rm == "ii" and on not in {"z", "c", "s", "zh", "ch", "sh"}:
                continue
            if rm in _VALID_HKK_RIMES:
                return True
    return False


def snap_maciver_hpp(
    ch: str,
    rule_base: str,
    rule_tone: str,
    tsv_1926_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    mac_hw_hpp: dict[str, list[str]],
    is_headword: bool = False,
) -> str:
    """3-tier calibration:
      1. `1926綜合.tsv` (human-curated Jiaying readings)
      2. `core_chars.json` `meixian`
      3. MacIver own single-reading accented headwords (handles missing `i` tone marks per p.1217!)
    """
    if not rule_base:
        return ""
    rule_checked = rule_tone in {"7", "8"}

    def _pick_from(cands_raw: list[str], allow_close: bool, preserve_onset: bool = False) -> str | None:
        if not cands_raw:
            return None
        cands = [pr._split_hpp_bt(re.sub(r"\*.*$", "", x)) for x in cands_raw]
        r_on, r_rm = pr._hpp_onset_rime(rule_base)
        depal = (pr.PAL_PAIR[r_on] + r_rm) if r_on in {"zh", "ch", "sh"} else rule_base
        exact = [t for b, t in cands if b == rule_base or (preserve_onset and b == depal)]
        if exact:
            base_out = rule_base
            if len(exact) == 1:
                return f"{base_out}{exact[0]}"
            if rule_tone in exact:
                return f"{base_out}{rule_tone}"
            same_par = [t for t in exact if (t in {"7", "8"}) == rule_checked]
            return f"{base_out}{same_par[0] if same_par else exact[0]}"
        if allow_close:
            close = [(b, t) for b, t in cands if _is_close_mac_base(rule_base, b, is_headword)]
            # Preserve explicit MacIver `ny-` (`ngi-`) onset when Tier 1 uses `ni-` (e.g., 逆 nyák -> ngiag8, not niag8)
            def _out_base(cand_b: str) -> str:
                if rule_base.startswith("ngi") and cand_b == "ni" + rule_base[3:]:
                    return rule_base
                return cand_b
            if len(close) == 1:
                return f"{_out_base(close[0][0])}{close[0][1]}"
            # If multiple close bases match the same onset/coda and only one shares rime family, pick if unique exact tone
            if close and rule_tone in {t for _, t in close}:
                matched = [(b, t) for b, t in close if t == rule_tone]
                if len(matched) == 1:
                    return f"{_out_base(matched[0][0])}{matched[0][1]}"
        return None

    # Tier 1: 1926綜合.tsv
    hit = _pick_from(tsv_1926_hpp.get(ch, []), allow_close=True, preserve_onset=False)
    if hit:
        return hit

    # Tier 2: core_chars["meixian"]
    hit = _pick_from(mx_hpp.get(ch, []), allow_close=False, preserve_onset=True)
    if hit:
        return hit

    # Headword missing `i` tone mark (e.g. p.1217 ERRATA `Khi` -> `ki2`): when
    # neither Tier 1 nor Tier 2 has an exact same-onset base, look for a unique
    # non-checked tone on the same base or its aspirated/unaspirated twin.
    if is_headword and rule_tone == "1" and "i" in rule_base:
        r_on, r_rm = pr._hpp_onset_rime(rule_base)
        twin_on = pr.ASP_PAIR.get(r_on, "")
        target_bases = {rule_base}
        if twin_on:
            target_bases.add(f"{twin_on}{r_rm}")
        tones: set[str] = set()
        for cands_raw in (tsv_1926_hpp.get(ch, []), mx_hpp.get(ch, [])):
            for raw in cands_raw:
                b, t = pr._split_hpp_bt(re.sub(r"\*.*$", "", raw))
                if b in target_bases and t not in {"7", "8"}:
                    tones.add(t)
        if len(tones) == 1:
            return f"{rule_base}{next(iter(tones))}"

    # Tier 3: MacIver's own accented headwords (only for subentries / unaccented `i` recovery)
    if not is_headword:
        hit = _pick_from(mac_hw_hpp.get(ch, []), allow_close=False, preserve_onset=False)
        if hit:
            return hit

    return f"{rule_base}{rule_tone}"


def _clean_rom_tokens(rom: str, hw_rom_primary: str, split_hyphens: bool = True) -> list[str]:
    """Extract primary-reading syllable tokens from a MacIver romanization string."""
    s = REGION_TAG_RE.sub("", rom)
    # Remove parenthetical alternates for primary reading (`a mi (me)` -> `a mi`)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = s.replace("’", "'").replace("‘", "'").replace("—", " ").replace("–", " ")
    if split_hyphens:
        s = re.sub(r"(?<=[^\s\-/(),;])-(?=[^\s\-/(),;])", " ", s)
    s = re.sub(r"[/,;]+", " ", s)
    out: list[str] = []
    hw_low = hw_rom_primary.lower()
    hw_init = hw_low[0] if hw_low else ""
    for raw_t in s.split():
        t = raw_t.strip(".,;:?!—–\"'[]()-、。，；：·•")
        if not t or not re.search(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]", t):
            continue
        if hw_init and t.lower() == hw_init:
            out.append(hw_low)
        else:
            out.append(t)
    return out


def expand_rom_abbrev(rom: str, hw_rom_primary: str) -> str:
    """Expand single-letter headword initial abbreviations (`t.`, `a.`, `c.`) in the romanization slot."""
    if not rom or not hw_rom_primary:
        return rom
    hw_low = hw_rom_primary.lower()
    hw_init = hw_low[0]
    if not hw_init.isalpha():
        return rom
    # Match standalone `<init>.` (case-insensitive) or trailing bare `<init>` before comma/end
    # Never touch `(C.)`/`(K.)`/`(F.)`
    def _repl(m: re.Match[str]) -> str:
        return hw_low

    s = re.sub(rf"(?<!\()(?<![A-Za-zÀ-ÿ]){re.escape(hw_init)}\.(?!\s*\))", _repl, rom, flags=re.I)
    # Also handle rare trailing bare initial at end of rom phrase (e.g., `thien hà vû t`)
    s = re.sub(rf"(?<=\s){re.escape(hw_init)}(?=\s*(?:\(|$))", _repl, s)
    return re.sub(r"\s+", " ", s).strip()


def mac_phrase_to_hpp(
    han: str,
    rom_raw: str,
    hw_rom_primary: str,
    is_headword: bool,
    tsv_1926_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    mac_hw_hpp: dict[str, list[str]],
) -> str:
    """Convert a MacIver headword or phrase reading into space-separated valid H++."""
    if is_headword:
        # Handle comma/slash multi-readings on headword line: `A, Á` or `Chin, Chìn`
        parts = [p.strip() for p in re.split(r"[,/]+", REGION_TAG_RE.sub("", rom_raw)) if p.strip()]
        # Strip parens if any
        alts: list[str] = []
        seen: set[str] = set()
        for p in parts:
            tok = re.sub(r"\([^)]*\)", "", p).strip().split()
            if not tok:
                continue
            b, t = maciver_syl_to_hpp_rule(tok[0])
            if not b:
                continue
            snapped = snap_maciver_hpp(han, b, t, tsv_1926_hpp, mx_hpp, mac_hw_hpp, is_headword=True)
            if snapped and is_valid_hpp_syl(snapped) and snapped not in seen:
                seen.add(snapped)
                alts.append(snapped)
        return " / ".join(alts)

    # Phrase / compound / sentence
    # Handle: (1) inline `[alt]` bracketed alternates (`sam fù [khù]`, `vut [thòng] sam`),
    #         (2) optional parenthetical syllable (`aù (kiok) hà`),
    #         (3) parallel `and` double readings (`chu ko and chu ka`),
    #         (4) `or` alternates (`sók liám or sók tsau`, `foi chhâng or (phiâng)`).
    chars = HAN_RE.findall(han)
    n_han = len(chars)
    rom_no_reg = REGION_TAG_RE.sub("", rom_raw)
    rom_no_brack = re.sub(r"\[[^\]]*\]", " ", rom_no_reg)
    rom_pre = re.sub(r"\bor\s+\(([^()]+)\)", r"or \1", rom_no_brack, flags=re.I)
    rom_pre = re.sub(r"\([^)]*\)", " ", rom_pre)
    or_parts = [p.strip() for p in re.split(r"\bor\b", rom_pre, flags=re.I) if p.strip()]

    def _pick_toks(part: str, expected_len: int) -> list[str]:
        nosplit = _clean_rom_tokens(part, hw_rom_primary, split_hyphens=False)
        if expected_len > 0 and len(nosplit) == expected_len and any("-" in t for t in nosplit):
            all_ok = True
            for tok in nosplit:
                b_t, t_t = maciver_syl_to_hpp_rule(tok)
                if not b_t or not is_valid_hpp_syl(f"{b_t}{t_t}"):
                    all_ok = False
                    break
            if all_ok:
                return nosplit
        return _clean_rom_tokens(part, hw_rom_primary, split_hyphens=True)

    alt_tok_lists: list[list[str]] = []
    if len(or_parts) == 2:
        left_toks = _pick_toks(or_parts[0], n_han)
        right_toks = _pick_toks(or_parts[1], n_han)
        if left_toks and right_toks and len(left_toks) + len(right_toks) == n_han + 1:
            alt_tok_lists = [left_toks, left_toks[: -len(right_toks)] + right_toks]
        else:
            alt_tok_lists = [toks for toks in (left_toks, right_toks) if toks]
    elif len(or_parts) > 2:
        alt_tok_lists = [toks for p in or_parts if (toks := _pick_toks(p, n_han))]
    else:
        # Parallel `and` double readings (`chu ko and chu ka`, `nyên pen and khén pen`)
        and_parts = [p.strip() for p in re.split(r"\band\b", rom_pre, flags=re.I) if p.strip()]
        if len(and_parts) == 2 and n_han >= 2:
            l_and = _pick_toks(and_parts[0], n_han)
            r_and = _pick_toks(and_parts[1], n_han)
            if len(l_and) == n_han and len(r_and) == n_han:
                alt_tok_lists = [l_and, r_and]
        if not alt_tok_lists:
            single_toks = _pick_toks(rom_pre, n_han)
            alt_tok_lists = [single_toks] if single_toks else []

    # Optional single parenthetical syllable (`aù (kiok) hà`, `(chhún) chot`, `vûn chung tì (kiun)`)
    if len(or_parts) <= 1 and n_han > 0:
        pms = list(re.finditer(r"\(([^()]+)\)", rom_no_brack))
        if len(pms) == 1:
            inner = pms[0].group(1).strip()
            if inner and not re.search(r"[,/]|\b(?:also|or|and|lit|fig)\b", inner, re.I):
                base_len = len(alt_tok_lists[0]) if alt_tok_lists else 0
                if base_len != n_han:
                    unwrapped = rom_no_brack[: pms[0].start()] + " " + inner + " " + rom_no_brack[pms[0].end() :]
                    u_toks = _pick_toks(unwrapped, n_han)
                    if len(u_toks) == n_han:
                        alt_tok_lists = [u_toks]

    # Single square-bracket inline alternate (`sam fù [khù]` -> `sam fù` / `sam khù`, `vut [thòng] sam` -> `vut sam` / `thòng sam`)
    bms = list(re.finditer(r"\[([^\[\]]+)\]", rom_no_reg))
    if len(bms) == 1 and n_han > 0 and alt_tok_lists and len(alt_tok_lists[0]) == n_han:
        bm = bms[0]
        b_inner = re.sub(r"\([^)]*\)", " ", bm.group(1)).strip()
        b_toks = _pick_toks(b_inner, 0)
        if b_toks and not re.search(r"[,;]|\b(?:also|or|and)\b", b_inner, re.I):
            before_s = re.sub(r"\([^)]*\)", " ", rom_no_reg[: bm.start()])
            after_s = re.sub(r"\([^)]*\)", " ", rom_no_reg[bm.end() :])
            bef_toks = _pick_toks(before_s, 0)
            aft_toks = _pick_toks(after_s, 0)
            if len(bef_toks) >= len(b_toks) and len(bef_toks) + len(aft_toks) == n_han:
                alt_tok_lists.append(bef_toks[: -len(b_toks)] + b_toks + aft_toks)

    seen_alts: list[str] = []
    for toks in alt_tok_lists:
        res: list[str] = []
        valid_alt = True
        aligned = len(toks) == len(chars) and len(chars) > 0
        for idx, tok in enumerate(toks):
            b, t = maciver_syl_to_hpp_rule(tok)
            if not b:
                valid_alt = False
                break
            ch = chars[idx] if aligned else ""
            snapped = snap_maciver_hpp(ch, b, t, tsv_1926_hpp, mx_hpp, mac_hw_hpp, is_headword=False)
            if not is_valid_hpp_syl(snapped):
                # Try exact rule without tone drift or skip invalid alternate
                cand = f"{b}{t}"
                if is_valid_hpp_syl(cand):
                    snapped = cand
                else:
                    valid_alt = False
                    break
            res.append(snapped)
        if valid_alt and res:
            joined = " ".join(res)
            if joined not in seen_alts:
                seen_alts.append(joined)
    return " / ".join(seen_alts)


def normalize_mac_hanzi_slot(han: str, hw_char: str) -> str:
    """Normalize ditto glyphs ONLY inside the Hanzi slot.

    Handles `|`, `丨`, standalone `I`, and OCR-confused ditto glyphs `l`, `1`,
    `]`, `」` and `—` (em dash adjacent to a ditto marker stands for 一, as in
    `— | 橋` -> 一洲橋; otherwise `—` is a ditto glyph as in `—樹木` -> 斫樹木).
    """
    s = han.replace("丨", "|")
    # Replace standalone `I` acting as ditto (`發 I`, `一張 I`, `I 面`, `孤 I`, `I 人`, `定人死 I`)
    s = re.sub(r"(^|[\s\u3000])I(?=$|[\s\u3000,])", r"\1|", s)
    s = re.sub(rf"(?<=[{HAN_CLS}])I(?=$|[\s\u3000,{HAN_CLS}])", "|", s)
    s = re.sub(rf"(^|[\s\u3000,])I(?=[{HAN_CLS}])", r"\1|", s)
    # OCR-confused ditto glyphs: lowercase l (143+ cases), digit 1, ] and 」.
    s = re.sub(r"(?<![A-Za-z])l(?![A-Za-z])", "|", s)
    s = re.sub(r"(?<![0-9A-Za-z])1(?![0-9A-Za-z])", "|", s)
    s = s.replace("]", "|").replace("」", "|")
    if "—" in s or "–" in s:
        chars = list(s)
        for i, ch in enumerate(chars):
            if ch not in {"—", "–"}:
                continue
            prev = next((c for c in reversed(chars[:i]) if not c.isspace()), "")
            nxt = next((c for c in chars[i + 1 :] if not c.isspace()), "")
            chars[i] = "一" if (prev == "|" or nxt == "|") else "|"
        s = "".join(chars)
    if hw_char and hw_char != "?":
        s = s.replace("|", hw_char)
    s = re.sub(r"[\s\u3000]+", "", s)
    # A Hanzi slot should never retain stray ASCII sentence periods.
    s = s.replace(".", "")
    return s


def _extract_hanzi_slot_prefix(text: str) -> tuple[str, str]:
    """Split a MacIver subentry line into its leading Hanzi slot and the remainder."""
    s = text
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if HAN_RE.match(ch) or ch in "|丨」]":
            i += 1
            continue
        if ch.isspace():
            i += 1
            continue
        if ch in "()（）":
            prev_ns = s[:i].rstrip()
            nxt_ns = s[i + 1 :].lstrip()
            prev_ch = prev_ns[-1] if prev_ns else ""
            nxt_ch = nxt_ns[0] if nxt_ns else ""
            if ch in "(（" and HAN_RE.match(nxt_ch):
                i += 1
                continue
            if ch in ")）" and (HAN_RE.match(prev_ch) or prev_ch in ")）"):
                i += 1
                continue
            break
        if ch == "I":
            prev = s[i - 1] if i > 0 else ""
            nxt = s[i + 1] if i + 1 < n else ""
            if (not prev or prev.isspace() or HAN_RE.match(prev) or prev in ",;") and (
                not nxt or nxt.isspace() or HAN_RE.match(nxt) or nxt in ",;"
            ):
                i += 1
                continue
            break
        if ch == "l":
            prev_ns = s[:i].rstrip()
            nxt_ns = s[i + 1 :].lstrip()
            prev_ch = prev_ns[-1] if prev_ns else ""
            nxt_ch = nxt_ns[0] if nxt_ns else ""
            next_ok = (not nxt_ch) or bool(HAN_RE.match(nxt_ch)) or nxt_ch in "|丨」,;()（）"
            prev_ok = (not prev_ch) or bool(HAN_RE.match(prev_ch)) or prev_ch in "|丨」,;()（）"
            if next_ok and prev_ok:
                i += 1
                continue
            break
        if ch == "1":
            prev = s[i - 1] if i > 0 else ""
            nxt = s[i + 1] if i + 1 < n else ""
            prev_ascii_alnum = bool(re.match(r"[A-Za-z0-9]", prev))
            nxt_ascii_alnum = bool(re.match(r"[A-Za-z0-9]", nxt))
            if not prev_ascii_alnum and not nxt_ascii_alnum:
                i += 1
                continue
            break
        if ch in "—–":
            i += 1
            continue
        break
    return s[:i].strip(), s[i:]


def _looks_like_hanzi_slot(s: str) -> bool:
    """Check if `s` is a valid MacIver subentry Hanzi slot (containing Hanzi or ditto)."""
    t = s.strip().replace("\u3000", " ")
    if not t or len(t) > 28:
        return False
    if "." in t or "，" in t or ";" in t:
        return False
    test = re.sub(r"(?<![A-Za-z])l(?![A-Za-z])", "|", t)
    test = re.sub(r"(?<![0-9A-Za-z])1(?![0-9A-Za-z])", "|", test)
    test = test.replace("]", "|").replace("」", "|").replace("—", "|").replace("–", "|")
    test = re.sub(r"(^|[\s])I(?=$|[\s,])", r"\1|", test)
    test = re.sub(rf"(?<=[{HAN_CLS}])I(?=$|[\s,{HAN_CLS}])", "|", test)
    test = re.sub(rf"(^|[\s,])I(?=[{HAN_CLS}])", r"\1|", test)
    # Any remaining ASCII Latin/digit/punctuation means this is not a pure Hanzi slot
    # (parentheses are allowed for inline Hanzi annotations such as `十張桌(席)`).
    if re.search(r"[A-Za-z0-9,;:!?\[\]{}]", test):
        return False
    # Must contain at least one Han char or ditto marker
    has_marker = bool(HAN_RE.search(test)) or ("|" in test) or ("丨" in test)
    if not has_marker:
        return False
    return True


def _looks_like_rom_token(tok: str, hw_init: str) -> bool:
    t = tok.strip(".,;:?!()[]\"'")
    if not t:
        return False
    if REGION_TAG_RE.match(tok.strip()):
        return True
    tl = t.lower()
    if hw_init and tl == hw_init:
        return True
    if any(ch in tl for ch in "âàáäãéèêëíìîïóòôöõúùûüṳńǹṅň"):
        return True
    # Bare ASCII syllable check
    b, _ = maciver_syl_to_hpp_rule(t)
    if not b:
        return False
    return is_valid_hpp_syl(f"{b}1") or is_valid_hpp_syl(f"{b}7")


def _split_rom_and_gloss(rest: str, hw_init: str) -> tuple[str, str]:
    """Split `<rom>, <english gloss>` respecting parenthetical variants and region tags."""
    s = rest.strip().replace("，", ", ")
    # Most MacIver subentries cleanly separate rom and gloss with a comma outside parentheses
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            left = s[:i].strip()
            right = s[i + 1:].strip()
            if left and right:
                return left, right
    # Fallback: split at first word that does NOT look like a MacIver syllable (e.g. `几 I, kí t. a kind-of sideboard.`)
    toks = s.split()
    rom_toks: list[str] = []
    idx = 0
    while idx < len(toks):
        raw = toks[idx]
        clean = raw.strip(".,;:?!()[]\"'")
        low = clean.lower()
        # A token ending with period (not `<hw_init>.`, not `(C.)`) often marks end of rom (`kí t. a kind-of`)
        if raw.endswith(".") and low != hw_init and not REGION_TAG_RE.match(raw):
            if _looks_like_rom_token(raw, hw_init) and idx + 1 < len(toks) and toks[idx + 1].lower() in ENGLISH_FIRST_WORDS:
                rom_toks.append(raw.rstrip("."))
                idx += 1
                break
        if rom_toks and low in ENGLISH_FIRST_WORDS and not any(ch in low for ch in "âàáäéèêëíìîïóòôöúùûüṳ"):
            # Guard: `a` as MacIver headword reading (`a.` or `a` matching hw_init `a`)
            if low == hw_init and (raw.endswith(".") or (idx + 1 < len(toks) and _looks_like_rom_token(toks[idx + 1], hw_init))):
                rom_toks.append(raw)
                idx += 1
                continue
            break
        if _looks_like_rom_token(raw, hw_init):
            rom_toks.append(raw)
            idx += 1
            continue
        break
    if rom_toks and idx < len(toks):
        return " ".join(rom_toks).strip(" ,"), " ".join(toks[idx:]).strip()
    return "", s


def parse_paired_subentry_line(line: str, hw_char: str, hw_rom_primary: str) -> list[tuple[str, str, str]]:
    """Parse a MacIver subentry line, splitting paired `, and ` / `, or ` subentries.

    Returns list of (hak_expanded, rom_expanded, gloss_raw).
    """
    s = line.strip().replace("，", ", ")
    # Normalize leading middle dots / spaces
    s = re.sub(r"^[•·\s]+", "", s)
    hw_init = hw_rom_primary[0].lower() if hw_rom_primary else ""

    # Check if line contains paired subentries:
    #   Case 1: `海 |, hôi c., and | 水, c. shúi, the tide.`
    #   Case 2: `| 子 a. tsù (tsái), | 人, and a. nyin, a dwarf.`
    #   Case 3: `分|, fun f., and 着|, chhók f., do.`
    pair_split_re = re.compile(
        rf"(?:,\s*(?:and|or)\s+|\s+(?:and|or)\s+)(?=(?:[{HAN_CLS}|丨]|I(?:\s|[{HAN_CLS}])))"
    )
    # Pre-split Case 2: `, | 人, and a. nyin,` -> insert split marker right before `, <han/ditto>, and <rom>`
    s_norm = re.sub(
        rf",\s*(?=(?:[{HAN_CLS}|丨]{{1,4}}(?:\s+[{HAN_CLS}|丨]){{0,2}}),\s*(?:and|or)\s+[a-z])",
        ", and ",
        s,
    )
    # Also handle `丨老, and á láu, a dumb person.` (`<han>, and <rom>`) -> normalize to `, and <han> <rom>`? No, keep as single pair with shared gloss via explicit split!
    parts = pair_split_re.split(s_norm)
    items: list[tuple[str, str, str]] = []
    shared_gloss = ""
    raw_pairs: list[tuple[str, str]] = []

    if len(parts) >= 2:
        # First check if the final piece actually has a leading Hanzi slot + rom + gloss (all paired items have Hanzi)
        for pi, part in enumerate(parts):
            pt = part.strip(" ,;")
            if not pt:
                continue
            # Split hanzi slot from rest: supports comma/space AND glued
            # `<Han>[.]<rom>` boundaries (`丨軛. s. a'`, `尷尬k.kǎi`, ...).
            h_raw, rest = _extract_hanzi_slot_prefix(pt)
            if not h_raw or not _looks_like_hanzi_slot(h_raw):
                continue
            rest = rest.lstrip(" ,;.")
            if not rest:
                continue
            # Guard against `海` swallowing `|` into `rest` (`|, hôi c.`)
            if rest.startswith(("|", "丨")):
                h_raw = (h_raw + " |").strip()
                rest = rest[1:].lstrip(" ,;")
            if pi == len(parts) - 1:
                # Special Case 2 tail: `| 人, and a. nyin, a dwarf.`
                rest = re.sub(r"^(?:and|or)\s+", "", rest, flags=re.I).strip()
                rom_p, gloss_p = _split_rom_and_gloss(rest, hw_init)
                if not rom_p and not gloss_p:
                    continue
                shared_gloss = gloss_p
                raw_pairs.append((h_raw, rom_p))
            else:
                rom_p = rest.strip(" ,")
                if "," in rom_p:
                    r1, _g1 = _split_rom_and_gloss(rom_p, hw_init)
                    if r1 and _looks_like_rom_token(r1.split()[0], hw_init):
                        raw_pairs.append((h_raw, r1))
                        continue
                raw_pairs.append((h_raw, rom_p))
        if raw_pairs and shared_gloss:
            for h_raw, rom_p in raw_pairs:
                h_exp = normalize_mac_hanzi_slot(h_raw, hw_char)
                r_exp = expand_rom_abbrev(rom_p.strip(" ,|丨"), hw_rom_primary)
                if h_exp and r_exp:
                    items.append((h_exp, r_exp, shared_gloss))
            if items:
                return items

    # Normal single subentry line: `<han>, <rom>, <gloss>`, `<han> <rom>, <gloss>`,
    # or glued `<han>[.]<rom>, <gloss>`.
    h_raw, rest = _extract_hanzi_slot_prefix(s)
    rest = rest.lstrip(" ,;.")
    if h_raw and rest and _looks_like_hanzi_slot(h_raw):
        rom_p, gloss_p = _split_rom_and_gloss(rest, hw_init)
        if rom_p and gloss_p:
            h_exp = normalize_mac_hanzi_slot(h_raw, hw_char)
            r_exp = expand_rom_abbrev(rom_p, hw_rom_primary)
            return [(h_exp, r_exp, gloss_p)]

    return []


def resolve_do_gloss(gloss: str, last_gloss: str) -> tuple[str, str]:
    """Resolve `do.` ditto gloss against `last_gloss` within the same headword block.

    Returns (resolved_gloss, updated_last_gloss).
    """
    g = gloss.strip()
    if not g:
        return "", last_gloss
    if DO_HEAD_RE.match(g):
        if not last_gloss:
            return g, last_gloss
        tail = DO_HEAD_RE.sub("", g, count=1).strip()
        base = last_gloss.rstrip(".").strip()
        if not tail:
            return base + ".", last_gloss
        if tail.startswith((",", ";", "(", "—", "–")):
            return f"{base} {tail}" if tail.startswith(("(", "—", "–")) else f"{base}{tail}", last_gloss
        return f"{base}; {tail}", last_gloss
    # Update last_gloss only when it's a real definition (not `Same as the last.`)
    if not re.match(r"^Same as the (?:last|above|foregoing)", g, re.I):
        return g, g
    return g, last_gloss


def _is_running_header_line(s: str) -> bool:
    if not s:
        return False
    if "HAKKA DICTIONARY" in s.upper():
        return True
    if PAGE_PAREN_RE.match(s):
        return True
    if s.startswith("## "):
        return True
    # Running header tokens like `SET.`, `SEU.`, `AI. HAKKA DICTIONARY. AK.`
    toks = s.split()
    if 1 <= len(toks) <= 3 and all(CAP_HEADER_TOKEN_RE.match(t) for t in toks):
        if all(len(t.rstrip(".")) >= 1 and len(t.rstrip(".")) <= 8 for t in toks):
            # Guard against actual ALL-CAPS headword? None in MacIver body!
            return True
    return False


def _looks_like_rom_only_subentry(s: str, hw_init: str) -> bool:
    """Detect colloquial romanized-only subentries (e.g., `t. na, the head.`, `pot m., to dream.`)."""
    if not s or not s[0].islower():
        return False
    # Contains `<hw_init>.` or comma before English gloss with valid rom prefix
    if "," not in s:
        return False
    left = s.split(",", 1)[0].strip()
    toks = left.split()
    if not (1 <= len(toks) <= 10):
        return False
    if hw_init and any(t.rstrip(".,;?!").lower() == hw_init and t.endswith(".") for t in toks):
        return True
    return all(_looks_like_rom_token(t, hw_init) for t in toks[: min(3, len(toks))]) and toks[0].lower() not in ENGLISH_FIRST_WORDS


def _is_valid_headword_rom(tok: str) -> bool:
    """Ensure `<HAN> <ROM>.` is truly a MacIver headword and not a subentry."""
    clean = tok.strip(".,;:?!'\" ")
    if not clean or not clean[0].isupper():
        return False
    if clean.lower() in {"i", "a"} and len(clean) == 1:
        # `阿 A.` is valid; check caller handles single-letter `A.` / `O.` / `M.` / `E.` / `U.`
        return clean.upper() in {"A", "E", "I", "O", "U", "M"}
    b, _ = maciver_syl_to_hpp_rule(clean)
    return bool(b) and (is_valid_hpp_syl(f"{b}1") or is_valid_hpp_syl(f"{b}7"))


def _clean_alt_rom(tok: str) -> str:
    return tok.strip(" .,;:?!*'\"()[]{}·•‘’")


def _extract_paren_readings(inner: str) -> list[str]:
    """Return uppercase MacIver readings if `inner` is purely a reading list."""
    s = inner.strip()
    if not s:
        return []
    readings: list[str] = []
    for raw in re.split(r"[\s,;/]+", s):
        tok = _clean_alt_rom(raw)
        if not tok:
            continue
        if tok.lower() in {"also", "read", "pronounced", "and", "or", "ill", "coll"}:
            continue
        if not _is_valid_headword_rom(tok):
            return []
        if tok not in readings:
            readings.append(tok)
    return readings


def _parse_leading_paren(rest: str) -> tuple[list[str], str] | None:
    """Parse a leading parenthetical alternate reading at the start of `rest`.

    Pure reading lists are stripped only when a gloss follows; non-reading
    parentheticals (e.g. explanatory notes) are preserved in the gloss.
    """
    if not rest.startswith("("):
        return None
    depth = 0
    close = -1
    for i, ch in enumerate(rest):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close = i
                break
    if close < 0:
        return None
    inner = rest[1:close]
    after = rest[close + 1 :]
    readings = _extract_paren_readings(inner)
    if readings:
        gloss = after.lstrip(" \u3000.,;:·•")
        if gloss:
            return readings, gloss
        # No gloss follows: do not strip the leading parenthetical reading.
        return [], rest.strip()
    return [], rest.strip()


def _parse_connector_rest(rest: str) -> tuple[list[str], str] | None:
    """Parse `and/or/also [read] <ROM> [(alt)] <gloss>` after the primary reading."""
    m = MAC_ALT_CONN_RE.match(rest)
    if not m:
        return None
    remaining = m.group(1).strip()
    alts: list[str] = []
    while True:
        m_tok = re.match(rf"^([{LATIN_LET}]{{1,12}})(.*)$", remaining)
        if not m_tok:
            return None
        tok, tail = m_tok.group(1), m_tok.group(2)
        if not _is_valid_headword_rom(tok) or tok.lower() == "see":
            return None
        if tok not in alts:
            alts.append(tok)
        tail_s = tail.lstrip()
        had_sep = False
        m_sep = re.match(r"^[.,;:·•]+", tail_s)
        if m_sep:
            had_sep = True
            tail_s = tail_s[m_sep.end():].lstrip()
        if tail_s.startswith("("):
            p = _parse_leading_paren(tail_s)
            if p is None:
                return None
            p_alts, p_gloss = p
            if p_alts:
                for x in p_alts:
                    if x not in alts:
                        alts.append(x)
                tail_s = p_gloss
                had_sep = True
        if tail_s and MAC_ALT_CONN_RE.match(tail_s):
            sub = _parse_connector_rest(tail_s)
            if sub:
                for x in sub[0]:
                    if x not in alts:
                        alts.append(x)
                return alts, sub[1]
        if tail_s and (had_sep or tail_s[0].isupper() or tail_s[0] in "\"'“”‘’(["):
            return alts, tail_s
        return None


def _parse_comma_rest(rest: str) -> tuple[list[str], str]:
    """Parse alternate readings / gloss after `<HAN> <ROM>, `."""
    if rest.startswith("("):
        p = _parse_leading_paren(rest)
        if p is not None:
            return p
    if re.match(r"^(?:also|read)\b", rest, re.I):
        p = _parse_connector_rest(rest)
        if p is not None:
            return p
    m_tok = re.match(rf"^([{LATIN_LET}]{{1,12}})(.*)$", rest)
    if m_tok and _is_valid_headword_rom(m_tok.group(1)):
        tok, tail = m_tok.group(1), m_tok.group(2)
        tail_s = tail.lstrip()
        if tail_s[:1] in {".", ","}:
            gloss = tail_s[1:].lstrip(" \u3000.,;:·•")
            if gloss:
                return [tok], gloss
    return [], rest


def parse_mac_headword_line(line: str) -> dict[str, Any] | None:
    """Parse a MacIver headword line, or return None if it is not one.

    Covers period/colon/comma endings, parenthetical alternates, `and/or/also`
    multi-readings, and unpunctuated `<HAN> <ROM> <Uppercase gloss>` lines.
    """
    m = MAC_HW_RE.match(line)
    if not m:
        return None
    ch = m.group(1)
    rom = m.group(2).strip()
    sep = m.group(3)
    rest = m.group(4).strip()
    if not rom or not _is_valid_headword_rom(rom):
        return None
    alt_roms: list[str] = []
    gloss = ""
    if sep == ".":
        rest0 = rest.lstrip("·•. ")
        if rest0.startswith("("):
            p = _parse_leading_paren(rest0)
            if p is not None and p[0]:
                alt_roms.extend(p[0])
                rest0 = p[1]
        while True:
            m_alt = re.match(rf"^([{LATIN_LET}]{{1,10}})\.\s+(.*)$", rest0)
            if m_alt and _is_valid_headword_rom(m_alt.group(1)) and m_alt.group(1).lower() != "see":
                alt = m_alt.group(1)
                if alt not in alt_roms:
                    alt_roms.append(alt)
                rest0 = m_alt.group(2).strip()
            else:
                break
        gloss = rest0
    elif sep == ":":
        gloss = rest.lstrip("·• ")
        if not gloss:
            return None
    elif sep == ",":
        # `<HAN> I, Ki t., ...`: `I` is a ditto glyph for the headword, not a reading.
        if len(rom) == 1 and rom.upper() == "I":
            return None
        if not rest:
            return None
        if not (
            rest.startswith("(")
            or re.match(r"^(?:also|read)\b", rest, re.I)
            or rest[0].isupper()
        ):
            return None
        alt_roms, gloss = _parse_comma_rest(rest)
        if not gloss:
            return None
    else:  # no punctuation between the reading and alternate / gloss
        rest0 = rest.lstrip("·• ")
        conn = _parse_connector_rest(rest0)
        if conn is not None:
            alt_roms, gloss = conn
        elif rest0.startswith("("):
            p = _parse_leading_paren(rest0)
            if p is None:
                return None
            alt_roms, gloss = p
            if not gloss:
                return None
        elif rest0 and (rest0[0].isupper() or rest0[0] in "\"'“”‘’("):
            gloss = rest0
        else:
            return None
    alt_roms = [a for i, a in enumerate(alt_roms) if a and a != rom and a not in alt_roms[:i]]
    return {"char": ch, "rom": rom, "gloss": gloss.strip(), "alt_roms": alt_roms}


_SECTION_DIALECT_RIME = MAC_CLOSE_RIME | {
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


def section_reading_compatible(
    ch: str,
    sec_base: str,
    tsv_1926_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
) -> bool:
    """Conservative phonology check for missing-rom headwords vs section reading."""
    known: set[str] = set()
    for raw in tsv_1926_hpp.get(ch, []) + mx_hpp.get(ch, []):
        b, _ = pr._split_hpp_bt(re.sub(r"\*.*$", "", raw))
        if b:
            known.add(b)
    if not sec_base or not known:
        return False
    if sec_base in known:
        return True
    r_on, r_rm = pr._hpp_onset_rime(sec_base)
    r_co = pr._hpp_coda_key(sec_base)
    for kb in known:
        if _is_close_mac_base(sec_base, kb, is_headword=False):
            return True
        k_on, k_rm = pr._hpp_onset_rime(kb)
        if r_on == k_on and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in _SECTION_DIALECT_RIME
        ):
            return True
        if pr.PAL_PAIR.get(r_on) == k_on and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in _SECTION_DIALECT_RIME
        ):
            return True
        if {r_on, k_on} <= {"ng", "n", ""} and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in _SECTION_DIALECT_RIME
        ):
            return True
        if {r_on, k_on} <= {"f", "v", "h"} and (r_rm == k_rm or (r_rm, k_rm) in _SECTION_DIALECT_RIME):
            return True
        if pr.ASP_PAIR.get(r_on) == k_on and pr._hpp_coda_key(kb) == r_co and (
            r_rm[:1] == k_rm[:1] or (r_rm, k_rm) in _SECTION_DIALECT_RIME
        ):
            return True
        if {r_on, k_on} <= {"l", "n"} and pr._hpp_coda_key(kb) == r_co and r_rm == k_rm:
            return True
        if r_on == k_on and pr._hpp_coda_key(kb) == r_co and {r_rm[:1], k_rm[:1]} <= {"u", "o"}:
            return True
    return False


def extract_also_reads(gloss: str) -> list[str]:
    extras: list[str] = []
    for m in ALSO_READ_RE.finditer(gloss):
        raw = (m.group(1) or m.group(2) or "").strip(" .;,()")
        for part in re.split(r"\s*(?:,|and|or)\s*", raw):
            p = part.strip(" .;,()’'")
            if p and p[0].isupper() and _is_valid_headword_rom(p):
                if p not in extras:
                    extras.append(p)
    return extras


def load_tsv_1926(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        ch, ipa = parts[0].strip(), parts[1].strip()
        hpp = pr.ipa_1926_to_hpp(ipa)
        if hpp and is_valid_hpp_syl(hpp) and hpp not in out[ch]:
            out[ch].append(hpp)
    return out


def verify_with_node_hakka(syllables: set[str], oh_root: Path) -> list[str]:
    """Run Node `@hakkacl/hakka` `parseSyllable(syl)` on every unique H++ syllable."""
    import subprocess
    if not syllables:
        return []
    pkg_js = oh_root / "node_modules" / "@hakkacl" / "hakka" / "src" / "index.js"
    if not pkg_js.exists():
        print(f"[WARN] {pkg_js} not found; skipping Node @hakkacl/hakka check")
        return []
    script = (
        f"import fs from 'node:fs';"
        f"import {{ parseSyllable }} from '{pkg_js}';"
        f"const list = JSON.parse(fs.readFileSync(0,'utf8'));"
        f"const bad = list.filter(s => !parseSyllable(s));"
        f"console.log(JSON.stringify(bad));"
    )
    res = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps(sorted(syllables), ensure_ascii=False),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=DEFAULT_MD)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--start-line", type=int, default=133)
    ap.add_argument("--end-line", type=int, default=75712)
    ap.add_argument("--tsv1926", type=Path, default=DEFAULT_TSV_1926)
    ap.add_argument("--core-chars", type=Path, default=DEFAULT_CORE_CHARS)
    ap.add_argument("--oh-data", type=Path, default=DEFAULT_OH_DIR)
    ap.add_argument("--corrections", type=Path, default=None)
    ap.add_argument("--version", default="0.1.0")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    tsv_1926_hpp = load_tsv_1926(args.tsv1926)
    core_chars = json.loads(args.core_chars.read_text(encoding="utf-8"))
    mx_hpp: dict[str, list[str]] = {
        ch: list(rec.get("r", {}).get("meixian", []))
        for ch, rec in core_chars.items()
        if rec.get("r", {}).get("meixian")
    }
    search_core = json.loads((args.oh_data / "search_core.json").read_text(encoding="utf-8"))
    search_ext = json.loads((args.oh_data / "search_extended.json").read_text(encoding="utf-8"))
    oh_words: set[str] = set()
    for arr in (search_core, search_ext):
        for rec in arr:
            if isinstance(rec, dict) and rec.get("w"):
                oh_words.add(str(rec["w"]))
            elif isinstance(rec, list) and rec:
                oh_words.add(str(rec[0]))

    char_rules, entry_patches = pr.load_corrections(args.corrections)
    entry_drops = pr.load_entry_drops(args.corrections)
    hw_char_patches: dict[tuple[int, str], str] = {}
    if args.corrections and args.corrections.exists():
        for raw_ln in args.corrections.read_text(encoding="utf-8").splitlines():
            if not raw_ln.strip() or raw_ln.startswith("#") or raw_ln.startswith("kind\t"):
                continue
            parts = raw_ln.split("\t")
            if len(parts) >= 5 and parts[0].strip() == "hw_char_patch" and parts[2].strip() == "h":
                m_ln = re.match(r"^L(\d+)$", parts[1].strip())
                if m_ln and parts[3].strip() and parts[4].strip():
                    hw_char_patches[(int(m_ln.group(1)), parts[3].strip())] = parts[4].strip()
    if char_rules or entry_patches or hw_char_patches or entry_drops:
        print(
            f"Loaded corrections: {len(char_rules)} char_syl_ocr, "
            f"{len(hw_char_patches)} hw_char_patch, {len(entry_patches)} entry_patch keys, "
            f"{len(entry_drops)} entry_drop keys"
        )

    all_lines = args.md.read_text(encoding="utf-8").splitlines()
    # Map line numbers 1-indexed inside [start_line, end_line]
    raw_slice = list(enumerate(all_lines[args.start_line - 1 : args.end_line], start=args.start_line))

    headwords: list[dict[str, Any]] = []
    subentries: list[dict[str, Any]] = []
    ocr_issues: list[dict[str, Any]] = []

    current_scan = 13
    current_page = 1
    current_hw: dict[str, Any] | None = None
    current_section_rom = ""
    current_section_base = ""
    last_gloss = ""
    last_item_ref: dict[str, Any] | None = None  # points to headword or latest subentry for line-wrap join
    pending_brace_hw: dict[str, Any] | None = None
    pending_brace_chars: list[str] = []

    hw_char_applied = 0

    def _emit_hw(ch: str, rom_raw: str, gloss: str, lno: int, pg: int, sc: int, alt_roms: list[str] | None = None, issue: str | None = None) -> dict[str, Any]:
        nonlocal current_hw, last_gloss, last_item_ref, hw_char_applied
        if (lno, ch) in hw_char_patches:
            ch = hw_char_patches[(lno, ch)]
            hw_char_applied += 1
        hw_id = f"maciver1926:L{lno}"
        # Extract primary rom (before any comma/slash)
        prim = re.split(r"[,/]", rom_raw)[0].strip()
        extra_also = extract_also_reads(gloss)
        all_roms = [prim] + [x for x in (alt_roms or []) if x and x != prim]
        for ar in extra_also:
            if ar not in all_roms:
                all_roms.append(ar)
        hw = {
            "id": hw_id,
            "char": ch,
            "rom_primary": prim,
            "rom_raw": ", ".join(all_roms),
            "gloss_raw": gloss.strip(),
            "book_page": pg,
            "scan": sc,
            "line": lno,
            "status": issue or "ok",
        }
        headwords.append(hw)
        current_hw = hw
        last_gloss = gloss.strip() if gloss.strip() else ""
        last_item_ref = {"kind": "hw", "obj": hw}
        return hw

    def _append_gloss(target_ref: dict[str, Any] | None, extra: str) -> None:
        nonlocal last_gloss
        if not target_ref or not extra:
            return
        obj = target_ref["obj"]
        cur = str(obj.get("gloss_raw", "")).strip()
        if not cur:
            obj["gloss_raw"] = extra
        elif cur.endswith("-") and not cur.endswith("--") and not cur.endswith("—"):
            # Join hyphenated English wrap (`to con-` + `demn` -> `to condemn`)
            obj["gloss_raw"] = cur[:-1] + extra.lstrip()
        else:
            obj["gloss_raw"] = f"{cur} {extra}"
        if target_ref["kind"] == "hw":
            last_gloss = str(obj["gloss_raw"])
        elif target_ref["kind"] == "sub":
            if not DO_HEAD_RE.match(str(obj["gloss_raw"])):
                last_gloss = str(obj["gloss_raw"])

    n_wrapped_joined = 0
    n_rom_only = 0
    n_do_resolved = 0
    n_do_unresolved = 0
    n_paired_splits = 0

    for lno, raw_line in raw_slice:
        # Handle inline scan marker (`...<!-- scan 13 -->`)
        scan_matches = SCAN_RE.findall(raw_line)
        line_no_comment = SCAN_RE.sub("", raw_line)
        # Also detect inline trailing `(2)` before scan marker
        m_trail_pg = re.search(r"\(\s*(\d{1,4})\s*\)\s*$", line_no_comment)
        if scan_matches and m_trail_pg and not line_no_comment[: m_trail_pg.start()].strip():
            current_page = int(m_trail_pg.group(1))
            current_scan = int(scan_matches[-1])
            continue
        if scan_matches:
            # Scan marker belongs to the end of THIS line; advance AFTER parsing line!
            next_scan = int(scan_matches[-1])
            next_page = max(1, next_scan - 12)
        else:
            next_scan = None
            next_page = None

        s = line_no_comment.strip()
        if s:
            # Check brace continuations first
            if pending_brace_hw is not None:
                mbc = MAC_HW_BRACE_CLOSE_RE.match(s)
                if mbc:
                    r2, gl = mbc.group(1).strip(), mbc.group(2).strip()
                    r1 = pending_brace_hw["rom1"]
                    _emit_hw(pending_brace_hw["char"], f"{r1}, {r2}", gl, pending_brace_hw["line"], current_page, current_scan)
                    pending_brace_hw = None
                    if next_scan is not None:
                        current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                    continue
                pending_brace_hw = None

            if pending_brace_chars:
                parsed_bc = parse_mac_headword_line(s)
                if parsed_bc:
                    chars = pending_brace_chars + [parsed_bc["char"]]
                    pending_brace_chars = []
                    for c_item in chars:
                        _emit_hw(
                            c_item,
                            parsed_bc["rom"],
                            parsed_bc["gloss"],
                            lno,
                            current_page,
                            current_scan,
                            alt_roms=parsed_bc.get("alt_roms"),
                        )
                    if next_scan is not None:
                        current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                    continue
                pending_brace_chars = []

            if _is_running_header_line(s):
                if next_scan is not None:
                    current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                continue

            # Single syllable section header (`Ak.`, `Am.`, `Mut.`)
            if SECTION_SYL_RE.match(s) and len(s) <= 10 and " " not in s:
                current_section_rom = s.rstrip(".")
                current_section_base, _ = maciver_syl_to_hpp_rule(current_section_rom)
                if next_scan is not None:
                    current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                continue

            # Brace open `{ 豸`
            m_bopen_char = re.match(rf"^\{{\s*([{HAN_CLS}])$", s)
            if m_bopen_char:
                pending_brace_chars = [m_bopen_char.group(1)]
                if next_scan is not None:
                    current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                continue

            # Brace inline `怔 {Chin. / Chìn. Restless, afraid.`
            m_bi = MAC_HW_BRACE_INLINE_RE.match(s)
            if m_bi:
                _emit_hw(m_bi.group(1), f"{m_bi.group(2)}, {m_bi.group(3)}", m_bi.group(4).strip(), lno, current_page, current_scan)
                if next_scan is not None:
                    current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                continue

            # Brace open `正 { Chàng.`
            m_bo = MAC_HW_BRACE_OPEN_RE.match(s)
            if m_bo:
                pending_brace_hw = {"char": m_bo.group(1), "rom1": m_bo.group(2), "line": lno}
                if next_scan is not None:
                    current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                continue

            # IDS sequence headword (`⿱日能 Chhâu. ...`)
            m_ids = MAC_IDS_HW_RE.match(s)
            if m_ids:
                ocr_issues.append({
                    "issue": "ids_headword",
                    "char": m_ids.group(1),
                    "rom": m_ids.group(2),
                    "gloss": m_ids.group(3)[:100],
                    "line": lno,
                    "book_page": current_page,
                    "scan": current_scan,
                })
                _emit_hw("?", m_ids.group(2), m_ids.group(3).strip(), lno, current_page, current_scan, issue="ids_headword")
                if next_scan is not None:
                    current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                continue

            # Normal headword line: `阿 A. · A prefix...` / `埃Ai. Dust.` /
            # `驕 Kiau: Proud...` / `誰 Shúi, An initial...` / `歡 Fon (Fan). ...`
            parsed_hw = parse_mac_headword_line(s)
            if parsed_hw:
                _emit_hw(
                    parsed_hw["char"],
                    parsed_hw["rom"],
                    parsed_hw["gloss"],
                    lno,
                    current_page,
                    current_scan,
                    alt_roms=parsed_hw.get("alt_roms"),
                )
                if next_scan is not None:
                    current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                continue

            # Missing-Hanzi / colloquial tone headword (`Â. To strive with.`)
            m_rhw = MAC_ROM_HW_RE.match(s)
            if m_rhw and _is_valid_headword_rom(m_rhw.group(1)):
                r1, rest = m_rhw.group(1), m_rhw.group(2).strip()
                # Exclude single-letter `A.` followed by Hanzi/rom subentry (`A. pán a, the contents...`)
                if not (len(r1) == 1 and rest and rest[0].islower() and "," in rest):
                    ocr_issues.append({
                        "issue": "missing_char_hw",
                        "char": "?",
                        "rom": r1,
                        "gloss": rest[:100],
                        "line": lno,
                        "book_page": current_page,
                        "scan": current_scan,
                    })
                    _emit_hw("?", r1, rest, lno, current_page, current_scan, issue="missing_char")
                    if next_scan is not None:
                        current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                    continue

            # Missing-rom headword under section syllable (`白 White, hoary.` / `洶 Noise...`)
            m_mr = MAC_MISSING_ROM_RE.match(s)
            if m_mr and current_section_base:
                mr_ch, mr_word, mr_tail = m_mr.group(1), m_mr.group(2), m_mr.group(3)
                if (
                    mr_ch not in {"丨", "|"}
                    and not _is_valid_headword_rom(mr_word)
                    and not (mr_tail[:1] and unicodedata.category(mr_tail[0]) == "Mn")
                    and not mr_tail[:1].islower()
                    and not (mr_tail.startswith(".") and mr_tail[1:].strip()[:1].isupper())
                    and section_reading_compatible(mr_ch, current_section_base, tsv_1926_hpp, mx_hpp)
                ):
                    _emit_hw(
                        mr_ch,
                        current_section_rom,
                        (mr_word + mr_tail).strip(),
                        lno,
                        current_page,
                        current_scan,
                    )
                    if next_scan is not None:
                        current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                    continue

            # Subentry under active headword
            if current_hw is not None:
                hw_ch = str(current_hw["char"])
                hw_rom = str(current_hw["rom_primary"])
                hw_init = hw_rom[0].lower() if hw_rom else ""

                parsed_subs = parse_paired_subentry_line(s, hw_ch, hw_rom)
                if parsed_subs:
                    if len(parsed_subs) > 1:
                        n_paired_splits += 1
                    for hak_exp, rom_exp, gl_raw in parsed_subs:
                        was_do = bool(DO_HEAD_RE.match(gl_raw))
                        gl_res, last_gloss = resolve_do_gloss(gl_raw, last_gloss)
                        if was_do:
                            if DO_HEAD_RE.match(gl_res):
                                n_do_unresolved += 1
                            else:
                                n_do_resolved += 1
                        sub_obj = {
                            "headword_id": current_hw["id"],
                            "hw_char": hw_ch,
                            "hw_rom": hw_rom,
                            "kind": "colloquial" if hw_ch != "?" else "missing_hw_sub",
                            "hak_expanded": hak_exp,
                            "rom_raw": rom_exp,
                            "gloss_raw": gl_res,
                            "book_page": current_page,
                            "scan": current_scan,
                            "line": lno,
                            "was_do": was_do,
                        }
                        subentries.append(sub_obj)
                        last_item_ref = {"kind": "sub", "obj": sub_obj}
                    if next_scan is not None:
                        current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                    continue

                # Check romanized-only colloquial subentry (record in subentries.jsonl; don't glue onto prev gloss!)
                if _looks_like_rom_only_subentry(s, hw_init):
                    n_rom_only += 1
                    r_p, g_p = _split_rom_and_gloss(s, hw_init)
                    if r_p and g_p:
                        was_do = bool(DO_HEAD_RE.match(g_p))
                        gl_res, last_gloss = resolve_do_gloss(g_p, last_gloss)
                        sub_obj = {
                            "headword_id": current_hw["id"],
                            "hw_char": hw_ch,
                            "hw_rom": hw_rom,
                            "kind": "colloquial_rom",
                            "hak_expanded": "",
                            "rom_raw": expand_rom_abbrev(r_p, hw_rom),
                            "gloss_raw": gl_res,
                            "book_page": current_page,
                            "scan": current_scan,
                            "line": lno,
                            "was_do": was_do,
                        }
                        subentries.append(sub_obj)
                        last_item_ref = {"kind": "sub", "obj": sub_obj}
                        if next_scan is not None:
                            current_scan, current_page = next_scan, next_page  # type: ignore[assignment]
                        continue

                # Continuation line of previous headword/subentry gloss (e.g., `to con-\n` + `demn a criminal to death.`)
                if last_item_ref is not None and (
                    s[0].islower()
                    or s[0] in {"(", "[", "—", "–", ";", ","}
                    or str(last_item_ref["obj"].get("gloss_raw", "")).endswith("-")
                    or (last_item_ref["kind"] == "hw" and not HAN_RE.search(s[:6]) and "," not in s[:20])
                    or (last_item_ref["kind"] == "hw" and s[0].isupper() and not HAN_RE.search(s[:4]) and len(s.split()) >= 2)
                ):
                    _append_gloss(last_item_ref, s)
                    n_wrapped_joined += 1

        if next_scan is not None:
            current_scan, current_page = next_scan, next_page  # type: ignore[assignment]

    # Build Tier 3 lookup from MacIver's own single-reading accented headwords
    mac_hw_hpp: dict[str, list[str]] = defaultdict(list)
    for hw in headwords:
        ch = str(hw["char"])
        if ch == "?" or not SINGLE_HAN_RE.match(ch):
            continue
        prim = str(hw["rom_primary"])
        # Only use headwords carrying explicit diacritic or checked consonant (never unaccented ambiguous `i`)
        if "," in str(hw["rom_raw"]):
            continue
        b, t = maciver_syl_to_hpp_rule(prim)
        if b and is_valid_hpp_syl(f"{b}{t}"):
            if t in {"2", "3", "5", "8"} or (t == "1" and "i" not in b):
                hpp_val = f"{b}{t}"
                if hpp_val not in mac_hw_hpp[ch]:
                    mac_hw_hpp[ch].append(hpp_val)

    # Assemble single-char senses and multi-char colloquial compound senses
    char_senses: dict[str, list[dict[str, Any]]] = defaultdict(list)
    hw_to_sense_idx: dict[str, tuple[str, int]] = {}
    hw_ex_lists: dict[str, list[dict[str, Any]]] = defaultdict(list)
    word_senses: dict[str, list[dict[str, Any]]] = defaultdict(list)
    word_seen_rg: dict[str, set[tuple[str, str]]] = defaultdict(set)
    char_ocr_applied = 0

    for hw in headwords:
        ch = str(hw["char"])
        if ch == "?" or not SINGLE_HAN_RE.match(ch):
            continue
        rom = str(hw["rom_raw"]).strip()
        gloss = str(hw["gloss_raw"]).strip()
        if not gloss:
            continue
        hpp = mac_phrase_to_hpp(ch, rom, str(hw["rom_primary"]), True, tsv_1926_hpp, mx_hpp, mac_hw_hpp)
        s_obj: dict[str, Any] = {"r": rom, "g": gloss, "l": "en"}
        if hpp:
            s_obj["hpp"] = hpp
        if hw["book_page"]:
            s_obj["p"] = hw["book_page"]
        idx = len(char_senses[ch])
        char_senses[ch].append(s_obj)
        hw_to_sense_idx[str(hw["id"])] = (ch, idx)

    for sub in subentries:
        if sub["kind"] != "colloquial":
            continue
        hid = str(sub["headword_id"])
        if hid not in hw_to_sense_idx:
            continue
        ch, s_idx = hw_to_sense_idx[hid]
        hak_exp = str(sub["hak_expanded"]).strip()
        rom = str(sub["rom_raw"]).strip()
        gloss = str(sub["gloss_raw"]).strip()
        if not hak_exp or not gloss or not HAN_RE.search(hak_exp):
            continue
        hw_rom = str(sub["hw_rom"])
        hpp_s = mac_phrase_to_hpp(hak_exp, rom, hw_rom, False, tsv_1926_hpp, mx_hpp, mac_hw_hpp)
        if char_rules:
            hak_corr, chg = pr.apply_char_syl_corrections(hak_exp, hpp_s, char_rules)
            if chg:
                hak_exp = hak_corr
                char_ocr_applied += 1
                hpp_s = mac_phrase_to_hpp(hak_exp, rom, hw_rom, False, tsv_1926_hpp, mx_hpp, mac_hw_hpp)

        ex_obj: dict[str, Any] = {"h": hak_exp, "r": rom, "g": gloss[:320]}
        if hpp_s:
            ex_obj["hpp"] = hpp_s
        hw_ex_lists[hid].append(ex_obj)

        # Standalone 2..4 char compound entries (deduped)
        pure_han = "".join(HAN_RE.findall(hak_exp))
        if 2 <= len(pure_han) <= 4 and pure_han == hak_exp:
            target_keys = [hak_exp]
            for mk in pr.generate_modern_keys(hak_exp):
                mks = str(mk)
                if mks != hak_exp and mks in oh_words:
                    target_keys.append(mks)
            for key in target_keys:
                rg = (rom.lower(), gloss.lower())
                if rg in word_seen_rg[key]:
                    continue
                word_seen_rg[key].add(rg)
                w_obj: dict[str, Any] = {"r": rom, "g": gloss[:320], "l": "en"}
                if hpp_s:
                    w_obj["hpp"] = hpp_s
                if sub["book_page"]:
                    w_obj["p"] = sub["book_page"]
                word_senses[key].append(w_obj)

    # Attach up to 6 `ex` per headword sense
    for hid, ex_list in hw_ex_lists.items():
        ch, s_idx = hw_to_sense_idx[hid]
        if ex_list:
            # Prefer clean short compounds/phrases (<= 10 chars) and preserve original order
            char_senses[ch][s_idx]["ex"] = ex_list[:6]

    # Combine entries
    all_titles = sorted(set(char_senses.keys()) | set(word_senses.keys()))
    entries_out: dict[str, list[dict[str, Any]]] = {}
    for title in all_titles:
        senses = char_senses.get(title) if len(title) == 1 else word_senses.get(title)
        if senses:
            entries_out[title] = senses[:6]

    # Apply targeted entry_patch corrections (with safe compound headword re-keying!)
    applied_patches = 0
    renamed_compounds = 0
    if entry_patches:
        pending_moves: list[tuple[str, int, str, dict[str, Any]]] = []
        drop_indices: dict[str, set[int]] = defaultdict(set)
        for (p_title, p_si, p_kind, p_idx), p_fields in entry_patches.items():
            slist = entries_out.get(p_title)
            if not slist or p_si >= len(slist):
                continue
            target_obj: dict[str, Any] | None = None
            if p_kind == "sense":
                target_obj = slist[p_si]
            elif p_kind in {"ex", "litEx"}:
                sub_l = slist[p_si].get(p_kind)
                if isinstance(sub_l, list) and p_idx < len(sub_l):
                    target_obj = sub_l[p_idx]
            if target_obj is None:
                continue

            if p_kind == "sense" and "h" in p_fields and len(p_title) >= 2:
                new_title = str(p_fields["h"]).strip()
                if "r" in p_fields:
                    target_obj["r"] = p_fields["r"]
                if "g" in p_fields:
                    target_obj["g"] = p_fields["g"]
                if new_title and new_title != p_title:
                    new_hpp = mac_phrase_to_hpp(new_title, str(target_obj.get("r", "")), "", False, tsv_1926_hpp, mx_hpp, mac_hw_hpp)
                    if new_hpp:
                        target_obj["hpp"] = new_hpp
                    pending_moves.append((p_title, p_si, new_title, dict(target_obj)))
                    drop_indices[p_title].add(p_si)
                    applied_patches += 1
                    renamed_compounds += 1
                    continue
                if "r" in p_fields:
                    new_hpp = mac_phrase_to_hpp(p_title, str(target_obj.get("r", "")), "", False, tsv_1926_hpp, mx_hpp, mac_hw_hpp)
                    if new_hpp:
                        target_obj["hpp"] = new_hpp
                applied_patches += 1
                continue

            recalc = False
            for fld, val in p_fields.items():
                target_obj[fld] = val
                if fld in {"h", "r"}:
                    recalc = True
            if recalc:
                is_hw_p = p_kind == "sense" and len(p_title) == 1
                h_for_hpp = p_title if p_kind == "sense" else str(target_obj.get("h", ""))
                r_for_hpp = str(target_obj.get("r", ""))
                new_hpp = mac_phrase_to_hpp(h_for_hpp, r_for_hpp, r_for_hpp.split(",")[0].strip().split()[0] if is_hw_p and r_for_hpp else "", is_hw_p, tsv_1926_hpp, mx_hpp, mac_hw_hpp)
                if new_hpp:
                    target_obj["hpp"] = new_hpp
            applied_patches += 1

        for old_t, idxs in drop_indices.items():
            kept = [s for i_s, s in enumerate(entries_out[old_t]) if i_s not in idxs]
            if kept:
                entries_out[old_t] = kept
            else:
                del entries_out[old_t]
        for _old_t, _si, new_t, s_obj in pending_moves:
            dest = entries_out.setdefault(new_t, [])
            rg = (str(s_obj.get("r", "")).lower(), str(s_obj.get("g", "")).lower())
            if not any((str(x.get("r", "")).lower(), str(x.get("g", "")).lower()) == rg for x in dest):
                if len(dest) < 6:
                    dest.append(s_obj)
        print(f"Applied {applied_patches} entry_patch corrections (renamed {renamed_compounds} compound senses)")

    # Apply targeted entry_drop removals (verified OCR ghost/duplicate rows)
    if entry_drops:
        dropped_n = 0
        sense_drops: dict[str, set[int]] = defaultdict(set)
        sub_drops: dict[tuple[str, int, str], set[int]] = defaultdict(set)
        for p_title, p_si, p_kind, p_idx in entry_drops:
            if p_kind == "sense":
                sense_drops[p_title].add(p_si)
            elif p_kind in {"ex", "litEx"}:
                sub_drops[(p_title, p_si, p_kind)].add(p_idx)
        for (p_title, p_si, p_kind), idxs in sub_drops.items():
            slist = entries_out.get(p_title)
            if not slist or p_si >= len(slist):
                continue
            sub_l = slist[p_si].get(p_kind)
            if not isinstance(sub_l, list):
                continue
            kept_sub = [x for i_x, x in enumerate(sub_l) if i_x not in idxs]
            dropped_n += len(sub_l) - len(kept_sub)
            if kept_sub:
                slist[p_si][p_kind] = kept_sub
            else:
                slist[p_si].pop(p_kind, None)
        for p_title, idxs in sense_drops.items():
            slist = entries_out.get(p_title)
            if not slist:
                continue
            kept_s = [s for i_s, s in enumerate(slist) if i_s not in idxs]
            dropped_n += len(slist) - len(kept_s)
            if kept_s:
                entries_out[p_title] = kept_s
            else:
                del entries_out[p_title]
        print(f"Applied {dropped_n} entry_drop removals (from {len(entry_drops)} rules)")

    # Write intermediate JSONL + bundle + issues
    with (args.out_dir / "headwords.jsonl").open("w", encoding="utf-8") as fh:
        for hw in headwords:
            fh.write(json.dumps(hw, ensure_ascii=False) + "\n")
    with (args.out_dir / "subentries.jsonl").open("w", encoding="utf-8") as fs:
        for sub in subentries:
            fs.write(json.dumps(sub, ensure_ascii=False) + "\n")
    issues_txt = "\n".join(json.dumps(x, ensure_ascii=False) for x in ocr_issues) + ("\n" if ocr_issues else "")
    (args.out_dir / "ocr_issues.jsonl").write_text(issues_txt, encoding="utf-8")
    (args.out_dir / "ocr_issues.jsonl.gz").write_bytes(gzip.compress(issues_txt.encode("utf-8"), compresslevel=9))

    bundle_bytes = json.dumps(
        {"source": "maciver1926", "version": args.version, "entries": entries_out},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    bundle_gz = gzip.compress(bundle_bytes, compresslevel=9)
    (args.out_dir / "maciver1926.json.gz").write_bytes(bundle_gz)

    # Validate ALL H++ syllables against @hakkacl/hakka
    all_syls: set[str] = set()
    total_syl_occ = 0
    for slist in entries_out.values():
        for s in slist:
            for alt in str(s.get("hpp", "")).split("/"):
                for sy in alt.strip().split():
                    all_syls.add(sy)
                    total_syl_occ += 1
            for e in s.get("ex") or []:
                for alt in str(e.get("hpp", "")).split("/"):
                    for sy in alt.strip().split():
                        all_syls.add(sy)
                        total_syl_occ += 1
    bad_syls = verify_with_node_hakka(all_syls, args.oh_data.parent.parent)

    # Evaluate MacIver -> H++ conversion accuracy vs 1926綜合.tsv single-reading headwords
    eval_n = 0
    rule_base_ok = 0
    rule_full_ok = 0
    hyb_full_ok = 0
    miss_samples: list[tuple[str, str, str, str]] = []
    for hw in headwords:
        ch = str(hw["char"])
        if ch == "?" or not SINGLE_HAN_RE.match(ch):
            continue
        cands = tsv_1926_hpp.get(ch, [])
        if len(cands) != 1:
            continue
        rb, rt = maciver_syl_to_hpp_rule(str(hw["rom_primary"]))
        if not rb:
            continue
        tb, _tt = pr._split_hpp_bt(cands[0])
        hyb = snap_maciver_hpp(ch, rb, rt, tsv_1926_hpp, mx_hpp, mac_hw_hpp, is_headword=True)
        eval_n += 1
        if rb == tb:
            rule_base_ok += 1
        elif len(miss_samples) < 15:
            miss_samples.append((ch, str(hw["rom_primary"]), f"{rb}{rt}", cands[0]))
        if f"{rb}{rt}" == cands[0]:
            rule_full_ok += 1
        if hyb == cands[0]:
            hyb_full_ok += 1

    oh_overlap = sum(1 for k in entries_out if len(k) >= 2 and k in oh_words)
    n_senses = sum(len(v) for v in entries_out.values())
    n_ex = sum(len(s.get("ex") or []) for v in entries_out.values() for s in v)
    n_chars = sum(1 for k in entries_out if len(k) == 1)
    n_words = sum(1 for k in entries_out if len(k) >= 2)

    report = [
        f"# MacIver (1926)《客英大辭典》v{args.version} 解析報告",
        "",
        f"- 原始字頭行：`{len(headwords):,}`（有效漢字 `{sum(1 for h in headwords if h['char'] != '?'):,}` · 缺字/IDS `{len(ocr_issues):,}`）",
        f"- 原始子條目：`{len(subentries):,}`（漢字口語 `{sum(1 for x in subentries if x['kind']=='colloquial'):,}` · 純拼音口語 `{n_rom_only:,}` · 雙拼拆條 `{n_paired_splits:,}` · 折行拼接 `{n_wrapped_joined:,}`）",
        f"- `do.` 消解：已還原 **`{n_do_resolved:,}`** · 未能還原 `{n_do_unresolved:,}`",
        f"- `char_syl_ocr` 替換命中：`{char_ocr_applied:,}` · `hw_char_patch` 命中：`{hw_char_applied:,}`",
        f"- 釋出套件 `maciver1926.json.gz`：`{len(bundle_gz):,}` bytes",
        f"- 總收錄詞條頭：**`{len(entries_out):,}`**（單字 `{n_chars:,}` · 多字詞 `{n_words:,}`）· 義項 `{n_senses:,}` · 例詞/例句 `{n_ex:,}`",
        f"- OpenHakka 105k 詞表重合：`{oh_overlap:,}`",
        f"- MacIver → H++ 校驗（單讀音字頭 vs `1926綜合.tsv`，n={eval_n:,}）：純規則聲韻 **`{rule_base_ok*100/max(1,eval_n):.1f}%`** · 純規則含調 `{rule_full_ok*100/max(1,eval_n):.1f}%` · 三層校準含調 **`{hyb_full_ok*100/max(1,eval_n):.1f}%`**",
        f"- `@hakkacl/hakka` `parseSyllable` 核驗：`{total_syl_occ - len(bad_syls):,}`/`{total_syl_occ:,}`（非法音節類型：`{len(bad_syls)}` {bad_syls[:10]}）",
    ]
    (args.out_dir / "diagnostic_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))

    if miss_samples:
        print("\n=== Pure rule segmental mismatch samples ===")
        for ex in miss_samples:
            print(" ", ex)

    print("\n=== Spot checks ===")
    for k in ["發", "夢", "發夢", "頭", "定", "塞", "潮", "林", "革", "阿", "矮", "縊", "縊死", "縊頸", "自縊", "塞漏竈", "鴉片"]:
        val = entries_out.get(k)
        print(f"[{k}]:", json.dumps(val[:1], ensure_ascii=False)[:420] if val else "MISSING")


if __name__ == "__main__":
    main()
