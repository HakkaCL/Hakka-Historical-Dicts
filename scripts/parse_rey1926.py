#!/usr/bin/env python3
"""Deterministic parser (v2) and hist_lex shard exporter for Charles Rey (1926),
Dictionnaire Chinois-Français dialecte Hac-ka (OCR draft).

Outputs:
  - /Users/trenton/Projects/Hagngi-Data/_scratch/rey1926_out/{headwords,subentries,ocr_issues}.jsonl
  - /Users/trenton/Projects/Hagngi-Data/_scratch/rey1926_out/diagnostic_report.md
  - /Users/trenton/Projects/OpenHakka-web/public/data/hist_lex/x000..x255.json
"""

from __future__ import annotations

import gzip
import json
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
import argparse
from pathlib import Path

MD_PATH = Path(".")
UNIHAN_IRG = Path(".")
TSV_1926 = Path(".")
CORE_CHARS_PATH = Path(".")
OPENHAKKA_DATA: Path | None = None
HIST_LEX_DIR: Path | None = None
OUT_DIR = Path("data/rey1926")
NUM_BUCKETS = 256

HAN_CHAR_CLS = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f"
HAN_RE = re.compile(f"[{HAN_CHAR_CLS}]")
SCAN_RE = re.compile(r"<!--\s*scan\s+(\d+)\s*-->")
LATEX_SUP_RE = re.compile(r"\$\s*\^\{\s*(\d{1,3}(?:\s*,\s*\d{1,2})?)\s*\}\s*\$")
HEADER_PAGE_RE = re.compile(
    r"^(?:[A-Z'’\s]{1,12}[—–\-]+\s*(\d{1,4})\s*[—–\-]*|[—–\-]+\s*(\d{1,4})\s*[—–\-]+[A-Z'’\s]{0,12}|(\d{1,4}))$"
)
SECTION_RE = re.compile(r"^[A-Z][A-Z'’`\-]{0,7}$")

HW_START_RE = re.compile(
    rf"^[•\*·\s]*([{HAN_CHAR_CLS}])[.\-·]?\s*(\d{{1,3}})\s*,\s*(\d{{1,2}})\b"
)
HW_BARE_RAD_RE = re.compile(
    rf"^[•\*·\s]*([{HAN_CHAR_CLS}])[.\-·]?\s*(\d{{1,3}})\s+(?=[{HAN_CHAR_CLS}A-ZÂÀÁÄÃĀĂÉÈÊËÍÌÎÏÓÒÔÖÕÚÙÛÜ])"
)
HW_MISSING_GLYPH_RE = re.compile(
    r"^[•\*·\s]*(\d{1,3})\s*,\s*(\d{1,2})\s+(?:(\d{1,3})\s*,\s*(\d{1,2})\s+)?([A-ZÂÀÁÄÃĀĂÉÈÊËÍÌÎÏÓÒÔÖÕÚÙÛÜ][A-Za-zÀ-ÿ'’`.,\s\-]{0,24}[.\s])"
)
CROSS_REF_RE = re.compile(r"\(\s*V[.,]\s*([^)]+)\)")
CITATION_BODY = (
    r"V\.?\s*S\.?|Pr\.?|V\.?\s*J\.?|I\.?\s*J\.?|Cat\.?|Rev\.?|Div\.?|"
    r"H\.?\s*S\.?|R\.?\s*S\.?|D\.?\s*R\.?|Ep\.?|D\.?\s*C\.?|C\.?\s*P\.?|"
    r"7\.?\s*V\.?|A\.?\s*T\.?|N\.?\s*T\.?|S\.?\s*ep\.?|Ps\.?|M\.?\s*S\.?|L\.|l\.|J\.|"
    r"Matth\.[^)]*|Luc\.[^)]*|Marc\.[^)]*|Jean\.[^)]*"
)
CITATION_RE = re.compile(rf"\(\s*({CITATION_BODY})[^)]*\)")
STANDALONE_CITE_RE = re.compile(rf"^\(\s*({CITATION_BODY})[^)]*\)\.?$")

CLAUSE_PUNCT_RE = re.compile(r"[,，。？！?!；;：:]")

REY_PLAIN_MAP = str.maketrans({
    "’": "'", "‘": "'", "`": "'", "þ": "p", "ð": "d", "ŋ": "ng",
    "ı": "i", "ɛ": "e", "ฤ": "g", "ſ": "s",
    "ɪ": "i", "ʅ": "i", "ʐ": "i", "ꝝ": "y",
})

# Exact / regex OCR garbles of common Rey 1926 syllables (used for boundary detection & H++ conversion only; `r` stays verbatim).
OCR_REY_EXACT_MAP: dict[str, str] = {
    "前t": "yt",
    "ǰt": "yt", "ṅt": "yt", "ṣt": "yt", "ṝt": "yt", "syt": "yt", "ſyt": "yt",
    "ṗt": "yt", "ḫt": "yt", "ǧt": "yt", "ṡt": "yt", "sit": "yt", "ſit": "yt",
    "ŷt": "yt", "ýl": "yt", "ỳt": "yt", "ỷt": "yt", "ũt": "yt", "ẕt": "yt", "ṕt": "yt",
    "ṅn": "yn", "syn": "yn", "ſyn": "yn", "ṣn": "yn", "ǰn": "yn", "ǧn": "yn",
    "ṗn": "yn", "ṯn": "yn",
    "ḫm": "ym", "前": "y", "ǰ": "y", "ḫ": "y", "ṡ": "y", "ſy": "y", "sy": "y",
    "tchoul": "tchoù", "choul": "choù", "tchn": "tchin",
    "tñ": "tī", "t̃": "tī", "k'or": "k'oi", "t'or": "t'oi",
    "t'coú": "t'eoú", "t'coû": "t'eoû", "t'coù": "t'eoù", "k'coù": "k'eoù", "k'coú": "k'eoú",
    "tch'ǧc": "tch'ǒc", "trè": "tzè", "tsaz": "tsāi", "grîn": "gnîn", "grìn": "gnìn",
    "mŋ": "mg", "mฤ": "mg", "mğ": "mg", "mǧ": "mg", "mĝ": "mg",
}


def _normalize_ocr_rey_tok(tok: str) -> str:
    s = tok.strip(".,;:·•—–()[]\"?!«»").replace("\u0358", "").replace("’", "'").replace("‘", "'").replace("`", "'")
    s = s.rstrip("'*")
    if not s:
        return ""
    low_raw = s.lower()
    if low_raw in OCR_REY_EXACT_MAP:
        return OCR_REY_EXACT_MAP[low_raw]
    s = s.translate(REY_PLAIN_MAP)
    low = s.lower()
    if low in OCR_REY_EXACT_MAP:
        return OCR_REY_EXACT_MAP[low]
    # (ts'|p'|k'|l)z -> \1i (OCR misread of apical/high vowel `z`/`ī`)
    m_z = re.match(r"^(ts'|p'|k'|t'|l|s|ts|tz)z$", low)
    if m_z:
        return m_z.group(1) + "i"
    # Rey never uses `gu-` onset; `gu` + i/î/í/ì/ǐ is OCR confusion for `gn-`
    if re.match(r"^gu[iîíìǐïīĭ]", low):
        return "gn" + s[2:]
    # Stray trailing OCR tone digit attached to checked syllable (`k'ouoc7` -> `k'ouoc`)
    s = re.sub(r"([a-zÀ-ÿ])[1-9]$", r"\1", s)
    return s


def _split_hyphenated_rey_tok(tok: str) -> list[str]:
    clean = tok.strip(".,;:·•—–()[]\"?!«»")
    if "-" not in clean or clean.startswith("-") or clean.endswith("-"):
        return []
    parts = [p for p in clean.split("-") if p]
    return parts if len(parts) >= 2 else []

MODERN_CHAR_MAP: dict[str, str] = {
    "我": "𠊎",
    "別": "畀",
    "裡": "咧",
    "哩": "咧",
    "帛": "撇",
    "個": "个",
    "噌": "會",
    "麼": "冇",
    "咁": "恁",
    "子": "仔",
    "鍋": "鑊",
}

VALID_HPP_TONES = {"1", "2", "3", "5", "6", "7", "8"}

def ipa_1926_to_hpp(ipa: str) -> str:
    """Convert a 1926綜合.tsv IPA reading (e.g. `tʃʰɿ5`, `ȵet7`, `poŋ1`) into valid H++."""
    s = ipa.strip()
    m = re.match(r"^(.*?)([0-9]+)$", s)
    if not m:
        return ""
    body, tone = m.group(1), m.group(2)
    if tone not in VALID_HPP_TONES:
        return ""
    body = body.replace("\u0329", "").replace("\u030d", "")
    if body == "m":
        return f"m{tone}"
    if body == "ŋ":
        return f"ng{tone}"
    onset_map = (
        ("tʃʰ", "ch"),
        ("tʃ", "zh"),
        ("ʃ", "sh"),
        ("tsʰ", "c"),
        ("ts", "z"),
        ("s", "s"),
        ("pʰ", "p"),
        ("p", "b"),
        ("tʰ", "t"),
        ("t", "d"),
        ("kʰ", "k"),
        ("k", "g"),
        ("ȵ", "ȵ"),
        ("ŋ", "ng"),
        ("f", "f"),
        ("v", "v"),
        ("h", "h"),
        ("l", "l"),
        ("m", "m"),
        ("n", "n"),
    )
    onset = ""
    rem = body
    for src_on, dst_on in onset_map:
        if body.startswith(src_on):
            onset = dst_on
            rem = body[len(src_on):]
            break
    if onset == "ȵ":
        onset = "ng" if rem.startswith("i") else "ngi"
    rem = rem.replace("ɿ", "ii").replace("ŋ", "ng")
    if rem.endswith("p"):
        rem = rem[:-1] + "b"
    elif rem.endswith("t"):
        rem = rem[:-1] + "d"
    elif rem.endswith("k"):
        rem = rem[:-1] + "g"
    if not (onset + rem):
        return ""
    return f"{onset}{rem}{tone}"

def _extract_rey_tone_marks(syl: str) -> list[str]:
    clean = _normalize_ocr_rey_tok(syl).lower()
    nfd = unicodedata.normalize("NFD", clean)
    marks: list[str] = []
    prev_base = ""
    prev_prev = ""
    for ch in nfd:
        if ch == "\u0358":
            continue
        cat = unicodedata.category(ch)
        if cat == "Mn":
            # Ignore diaeresis on i after o/a (e.g. k'oï) and caron on g (e.g. mğ)
            if ch == "\u0308" and prev_base == "i" and prev_prev in {"o", "a"}:
                continue
            if prev_base == "g":
                continue
            if prev_base in {"a", "e", "i", "o", "u", "y", "m", "n"}:
                marks.append(ch)
        else:
            prev_prev = prev_base
            prev_base = ch
    return marks

def rey_syl_to_hpp_rule(syl: str) -> tuple[str, str]:
    """Deterministic rule-based conversion from one Rey (1926) syllable to (hpp_base, tone)."""
    raw = _normalize_ocr_rey_tok(syl)
    if not raw:
        return "", ""
    marks = _extract_rey_tone_marks(raw)
    plain = strip_diacritics(raw).lower().replace("·", "").replace("-", "").replace(".", "")
    plain = re.sub(r"[^a-z']", "", plain)
    if not plain:
        return "", ""

    # Syllabic nasals (incl. OCR variants `mǧ`, `mğ`, `m̃`, `mg`)
    if plain in {"mg", "m"}:
        base = "m"
    elif plain == "ng":
        base = "ng"
    elif plain == "tje":
        base = "zhii"
    elif plain in {"tche", "tch'e", "t'che"}:
        base = "chii"
    elif plain == "che":
        base = "shii"
    elif plain == "tze":
        base = "zii"
    elif plain in {"tse", "ts'e", "t'se"}:
        base = "cii"
    elif plain == "se":
        base = "sii"
    else:
        # Onset (longest match first)
        onset_rules = (
            ("tch'", "ch"),
            ("t'ch", "ch"),
            ("t'j", "ch"),
            ("tch", "zh"),
            ("tj", "zh"),
            ("ch", "sh"),
            ("ts'", "c"),
            ("t's", "c"),
            ("ts", "z"),
            ("tz", "z"),
            ("p'", "p"),
            ("p", "b"),
            ("t'", "t"),
            ("t", "d"),
            ("k'", "k"),
            ("k", "g"),
            ("gn", "gn"),
            ("ng", "ng"),
            ("y", "y"),
            ("w", "v"),
            ("v", "v"),
            ("f", "f"),
            ("h", "h"),
            ("l", "l"),
            ("m", "m"),
            ("n", "n"),
            ("s", "s"),
            ("j", "y"),
        )
        onset = ""
        rem = plain
        for src_on, dst_on in onset_rules:
            if plain.startswith(src_on):
                onset = dst_on
                rem = plain[len(src_on):]
                break
        if rem.startswith("'"):
            rem = rem[1:]

        if onset == "gn":
            onset = "ng"
            if not rem.startswith("i"):
                rem = "i" + rem
        elif onset == "y":
            onset = ""
            if not rem:
                rem = "i"
            elif not rem.startswith("i"):
                rem = "i" + rem

        # Rime normalization (in exact order)
        rem = rem.replace("oing", "ung").replace("oin", "un")
        rem = rem.replace("eou", "eu")
        rem = rem.replace("iou", "iu")
        if "ouon" in rem:
            rem = rem.replace("ouon", "on" if onset == "v" else "uon")
        rem = rem.replace("oua", "ua")
        rem = rem.replace("ou", "u")
        rem = rem.replace("oe", "oi")
        rem = rem.replace("ao", "au")
        if rem.endswith("nn"):
            rem = rem[:-1]
        if onset not in {"z", "c", "s", "zh", "ch", "sh"}:
            rem = re.sub(r"^ii+", "i", rem)
        elif rem != "ii":
            rem = re.sub(r"^ii+", "i", rem)
        if rem.endswith("c"):
            rem = rem[:-1] + "g"
        elif rem.endswith("p"):
            rem = rem[:-1] + "b"
        elif rem.endswith("t"):
            rem = rem[:-1] + "d"
        elif rem.endswith("k"):
            rem = rem[:-1] + "g"
        base = onset + rem

    is_checked = base.endswith(("b", "d")) or (base.endswith("g") and not base.endswith("ng"))
    if is_checked:
        if any(m in {"\u030c", "\u0306", "\u0301", "\u0308", "\u0300"} for m in marks):
            tone = "8"
        else:
            tone = "7"
    else:
        primary_mark = next(
            (m for m in marks if m in {"\u0302", "\u0300", "\u0301", "\u030c", "\u0304", "\u0303", "\u0306"}),
            "",
        )
        if primary_mark in {"\u0302", "\u030c"}:
            tone = "2"
        elif primary_mark == "\u0300":
            tone = "3"
        elif primary_mark == "\u0301":
            tone = "5"
        else:
            tone = "1"
    return base, tone

def _split_hpp_bt(hpp: str) -> tuple[str, str]:
    m = re.match(r"^([a-z]+)([0-9]+)$", hpp)
    return (m.group(1), m.group(2)) if m else (hpp, "")

def _hpp_coda_key(base: str) -> str:
    if base.endswith("ng"):
        return "ng"
    if base.endswith(("b", "d", "g", "m", "n")):
        return base[-1]
    return ""

def _hpp_onset_rime(base: str) -> tuple[str, str]:
    for on in ("ng", "zh", "ch", "sh", "b", "p", "d", "t", "g", "k", "z", "c", "s", "f", "v", "h", "l", "m", "n"):
        if base.startswith(on) and base != on:
            return on, base[len(on):]
    return "", base

ASP_PAIR = {
    "b": "p", "p": "b",
    "d": "t", "t": "d",
    "g": "k", "k": "g",
    "z": "c", "c": "z",
    "zh": "ch", "ch": "zh",
}

PAL_PAIR = {
    "z": "zh", "zh": "z",
    "c": "ch", "ch": "c",
    "s": "sh", "sh": "s",
}

CLOSE_RIME_EQUIV = {
    ("ii", "e"), ("e", "ii"),
    ("ii", "i"), ("i", "ii"),
    ("i", "ui"), ("ui", "i"),
}

def _is_close_ocr_base(rule_base: str, cand_base: str, is_headword: bool) -> bool:
    if _hpp_coda_key(rule_base) != _hpp_coda_key(cand_base):
        return False
    r_on, r_rm = _hpp_onset_rime(rule_base)
    c_on, c_rm = _hpp_onset_rime(cand_base)
    if r_on == c_on and (r_rm, c_rm) in CLOSE_RIME_EQUIV:
        return True
    if r_on == c_on and {r_on} <= {"ng", "n"} and r_rm == c_rm:
        return True
    if {r_on, c_on} == {"ng", "n"} and r_rm == c_rm:
        return True
    if not is_headword:
        if ASP_PAIR.get(r_on) == c_on and r_rm == c_rm:
            return True
        if PAL_PAIR.get(r_on) == c_on and r_rm == c_rm:
            return True
    return False

def snap_hpp_with_lexicon(
    ch: str,
    rule_base: str,
    rule_tone: str,
    tsv_1926_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    is_headword: bool = False,
) -> str:
    """2-tier anchor: verify/snap rule-converted (base, tone) against 1926綜合.tsv then Meixian H++."""
    if not rule_base:
        return ""
    rule_checked = rule_tone in {"7", "8"}

    # Tier 1: 1926綜合.tsv (human-curated 1926 Jiaying readings)
    cands_raw = tsv_1926_hpp.get(ch, [])
    if cands_raw:
        cands = [_split_hpp_bt(x) for x in cands_raw]
        exact = [t for b, t in cands if b == rule_base]
        if exact:
            if len(exact) == 1:
                return f"{rule_base}{exact[0]}"
            if rule_tone in exact:
                return f"{rule_base}{rule_tone}"
            same_par = [t for t in exact if (t in {"7", "8"}) == rule_checked]
            if same_par:
                return f"{rule_base}{same_par[0]}"
            return f"{rule_base}{exact[0]}"

        # Tight close-OCR match (unique candidate only)
        close = [(b, t) for b, t in cands if _is_close_ocr_base(rule_base, b, is_headword)]
        if len(close) == 1:
            return f"{close[0][0]}{close[0][1]}"

        # Handle OCR `sii`/`zii`/`cii` ↔ `se`/`ze`/`ce` even with multiple readings if unique base
        # Already handled above when len(close)==1; also allow exact `b` match for `ponn` -> `bun`/`bon`
        if rule_base == "bon":
            bon_bun = [(b, t) for b, t in cands if b in {"bun", "bon"}]
            if len(bon_bun) == 1:
                return f"{bon_bun[0][0]}{bon_bun[0][1]}"

    # Tier 2: core_chars["meixian"] (exact base match, preserving zh/ch/sh onset from rule_base)
    mx_raw = mx_hpp.get(ch, [])
    if mx_raw:
        mx_cands = [_split_hpp_bt(re.sub(r"\*.*$", "", x)) for x in mx_raw]
        r_on, r_rm = _hpp_onset_rime(rule_base)
        depal_base = (PAL_PAIR[r_on] + r_rm) if r_on in {"zh", "ch", "sh"} else rule_base
        exact_mx = [t for b, t in mx_cands if b == rule_base or b == depal_base]
        if exact_mx:
            if len(exact_mx) == 1:
                return f"{rule_base}{exact_mx[0]}"
            if rule_tone in exact_mx:
                return f"{rule_base}{rule_tone}"
            same_par = [t for t in exact_mx if (t in {"7", "8"}) == rule_checked]
            if same_par:
                return f"{rule_base}{same_par[0]}"
            return f"{rule_base}{exact_mx[0]}"

    return f"{rule_base}{rule_tone}"

def _expand_syl_tokens(syls: list[str]) -> list[str]:
    out: list[str] = []
    for s in syls:
        if re.match(r"^[1-9]$", s.strip(".,;:·•")):
            continue
        hp = _split_hyphenated_rey_tok(s)
        if hp:
            out.extend(hp)
        else:
            out.append(s)
    return out


def _convert_syl_list(
    han_chars: list[str],
    syls: list[str],
    tsv_1926_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    is_headword: bool = False,
) -> str:
    syls = _expand_syl_tokens(syls)
    out: list[str] = []
    aligned = (len(syls) == len(han_chars)) and (len(han_chars) > 0)
    for idx, syl in enumerate(syls):
        base, tone = rey_syl_to_hpp_rule(syl)
        if not base:
            continue
        if is_headword and len(han_chars) == 1:
            hpp = snap_hpp_with_lexicon(han_chars[0], base, tone, tsv_1926_hpp, mx_hpp, is_headword=True)
        elif aligned:
            hpp = snap_hpp_with_lexicon(han_chars[idx], base, tone, tsv_1926_hpp, mx_hpp, is_headword=False)
        else:
            hpp = f"{base}{tone}"
        out.append(hpp)
    return " ".join(out)

def rey_phrase_to_hpp(
    hak_expanded: str,
    rom_raw: str,
    is_headword: bool,
    tsv_1926_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
) -> str:
    """Convert a Rey (1926) headword or subentry reading string (including `ou` variants) to H++."""
    rom = rom_raw.strip()
    if not rom:
        return ""
    han_chars = HAN_RE.findall(hak_expanded)

    if is_headword:
        parts = [p.strip() for p in re.split(r"[,/]|\s+ou\s+", rom, flags=re.I) if p.strip()]
        seen: list[str] = []
        hw_ch = han_chars[0] if han_chars else ""
        for p in parts:
            tok = p.split()[0]
            base, tone = rey_syl_to_hpp_rule(tok)
            if not base:
                continue
            hpp = snap_hpp_with_lexicon(hw_ch, base, tone, tsv_1926_hpp, mx_hpp, is_headword=True) if hw_ch else f"{base}{tone}"
            if hpp and hpp not in seen:
                seen.append(hpp)
        return " / ".join(seen)

    # Subentry: collect alternative syllable lists handling parenthetical `(ou ...)` and inline `ou`
    alt_lists: list[list[str]] = []

    paren_matches = list(re.finditer(r"\(([^)]+)\)", rom))
    rom_no_paren = re.sub(r"\([^)]*\)", " ", rom)
    rom_no_paren = re.sub(r"\s+", " ", rom_no_paren).strip()

    def expand_inline_ou(seq_str: str) -> list[list[str]]:
        toks = [t for t in seq_str.split() if t.strip()]
        ou_idxs = [idx for idx, t in enumerate(toks) if _clean_tok_keep_acc(t).lower() == "ou"]
        if len(ou_idxs) == 1:
            oi = ou_idxs[0]
            before = toks[:oi]
            after = toks[oi + 1 :]
            if before and after:
                # Single-syllable inline alternate: `fât ou pôt moing`
                if len(before) + len(after) == len(han_chars) + 1:
                    return [before + after[1:], before[:-1] + after]
                # Full-phrase alternate: `yt ké ou yt tchâc äng`
                return [before, after]
        if ou_idxs:
            # Split cleanly on every `ou`
            chunks: list[list[str]] = []
            cur: list[str] = []
            for t in toks:
                if _clean_tok_keep_acc(t).lower() == "ou":
                    if cur:
                        chunks.append(cur)
                        cur = []
                else:
                    cur.append(t)
            if cur:
                chunks.append(cur)
            return chunks
        return [toks] if toks else []

    base_seqs = expand_inline_ou(rom_no_paren)
    alt_lists.extend(base_seqs)

    # Substitute parenthetical alternates `(ou ...)` or etymology `(mǧ oí)`
    if len(paren_matches) == 1:
        pm = paren_matches[0]
        inner = pm.group(1).strip()
        is_ou_paren = bool(re.match(r"^ou\s+", inner, re.I))
        inner_body = re.sub(r"^ou\s+", "", inner, flags=re.I).strip()
        inner_toks = [t for t in inner_body.split() if t.strip()]
        if inner_toks:
            before_toks = [t for t in rom[: pm.start()].split() if t.strip() and _clean_tok_keep_acc(t).lower() != "ou"]
            after_toks = [t for t in rom[pm.end() :].split() if t.strip() and _clean_tok_keep_acc(t).lower() != "ou"]
            if is_ou_paren and len(before_toks) >= len(inner_toks):
                sub_seq = before_toks[: -len(inner_toks)] + inner_toks + after_toks
                alt_lists.append(sub_seq)
            elif not is_ou_paren and len(before_toks) + len(after_toks) != len(han_chars):
                if len(before_toks) + len(inner_toks) + len(after_toks) == len(han_chars):
                    alt_lists = [before_toks + inner_toks + after_toks]
                elif len(inner_toks) == 2 and len(before_toks) >= 1 and len(before_toks) - 1 + len(inner_toks) + len(after_toks) == len(han_chars):
                    # Fused colloquial syllable + 2-syllable etymology note, e.g. `moé (mǧ oí) kaò`
                    alt_lists.append(before_toks[:-1] + inner_toks + after_toks)

    seen_out: list[str] = []
    for seq in alt_lists:
        conv = _convert_syl_list(han_chars, seq, tsv_1926_hpp, mx_hpp, is_headword=False)
        if conv and conv not in seen_out:
            seen_out.append(conv)
    return " / ".join(seen_out)

def fnv1a_bucket(text: str) -> int:
    h = 2166136261
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return h % NUM_BUCKETS

def strip_diacritics(s: str) -> str:
    s = s.translate(REY_PLAIN_MAP)
    nfd = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")

def rey_norm_syl(s: str) -> str:
    t = strip_diacritics(s).lower().strip(" .,;:!?·•\"'()-")
    return re.sub(r"[^a-z']", "", t)

def rey_onset_group(s: str) -> str:
    t = rey_norm_syl(s)
    if not t:
        return ""
    if t.startswith(("tch'", "t'ch", "t'j")):
        return "tsh"
    if t.startswith(("tch", "tj", "ts", "tz")):
        return "ts"
    if t.startswith("p'"):
        return "ph"
    if t.startswith("t'"):
        return "th"
    if t.startswith("k'"):
        return "kh"
    if t.startswith(("gn", "ng", "ny")):
        return "n"
    if t.startswith("ch"):
        return "s"
    if t.startswith(("ou", "vo", "v", "w")):
        return "v"
    if t.startswith(("y", "i", "j")):
        return "y"
    if t[0] in "aeiou":
        return "0"
    return t[0]

def rey_coda_group(s: str) -> str:
    t = rey_norm_syl(s).replace("'", "")
    if not t:
        return ""
    if t.endswith("ng"):
        return "ng"
    if t.endswith(("m", "n", "p", "t")):
        return t[-1]
    if t.endswith(("c", "k")):
        return "k"
    return "0"

def rey_vowel_group(s: str) -> str:
    t = rey_norm_syl(s).replace("'", "")
    t = re.sub(r"^(?:tch|tj|ts|tz|gn|ng|ny|ch|vo|ou|[ptkmnlfvshywj])+", "", t)
    t = re.sub(r"(?:ng|[mnptck])$", "", t)
    if not t:
        return ""
    if "a" in t:
        return "a"
    if "ou" in t or "o" in t:
        return "o"
    if "u" in t:
        return "u"
    if "e" in t:
        return "e"
    if "i" in t or "y" in t:
        return "i"
    return t[0]

def ipa_onset_group(s: str) -> str:
    t = s.strip().lower()
    if not t:
        return ""
    if t.startswith(("tʃʰ", "tsʰ", "tɕʰ", "tʂʰ")):
        return "tsh"
    if t.startswith(("tʃ", "ts", "tɕ", "tʂ")):
        return "ts"
    if t.startswith("pʰ"):
        return "ph"
    if t.startswith("tʰ"):
        return "th"
    if t.startswith("kʰ"):
        return "kh"
    if t.startswith(("ȵ", "ɲ", "ŋ", "n")):
        return "n"
    if t.startswith(("ʃ", "ɕ", "ʂ", "s")):
        return "s"
    if t.startswith(("v", "w", "u")):
        return "v"
    if t.startswith(("j", "i")):
        return "y"
    if t[0] in "aeiouəɔɛɨ":
        return "0"
    return t[0]

def ipa_coda_group(s: str) -> str:
    t = re.sub(r"[0-9⁰¹²³⁴⁵⁶⁷⁸⁹˩˨˧˦˥*]+$", "", s.strip().lower())
    if not t:
        return ""
    if t.endswith("ŋ"):
        return "ng"
    if t.endswith(("m", "n", "p", "t", "k")):
        return t[-1]
    if t.endswith("ʔ"):
        return "k"
    return "0"

def ipa_vowel_group(s: str) -> str:
    t = re.sub(r"[0-9⁰¹²³⁴⁵⁶⁷⁸⁹˩˨˧˦˥*]+$", "", s.strip().lower())
    t = re.sub(r"(?:ŋ|[mnptkʔ])$", "", t)
    if any(v in t for v in ("a", "ɑ", "ɐ")):
        return "a"
    if any(v in t for v in ("o", "ɔ")):
        return "o"
    if any(v in t for v in ("u", "ʊ")):
        return "u"
    if any(v in t for v in ("e", "ɛ", "ə")):
        return "e"
    if any(v in t for v in ("i", "ɨ", "ɪ", "y", "ɿ", "ʅ")):
        return "i"
    return ""

def load_unihan_rs() -> tuple[dict[str, set[tuple[int, int]]], dict[tuple[int, int], list[str]]]:
    char_rs: dict[str, set[tuple[int, int]]] = defaultdict(set)
    rs_chars: dict[tuple[int, int], list[str]] = defaultdict(list)
    with UNIHAN_IRG.open(encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or "\tkRSUnicode\t" not in line:
                continue
            cp_s, _, val = line.strip().split("\t", 2)
            ch = chr(int(cp_s[2:], 16))
            for tok in val.split():
                m = re.match(r"^(\d{1,3})'?\.(-?\d{1,2})$", tok)
                if not m:
                    continue
                rad, st = int(m.group(1)), int(m.group(2))
                char_rs[ch].add((rad, st))
                rs_chars[(rad, st)].append(ch)
    return char_rs, rs_chars

def load_1926_tsv() -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    if not TSV_1926.exists():
        return out
    with TSV_1926.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2:
                out[parts[0].strip()].append(parts[1].strip())
    return out

def rank_candidates(
    rad: int,
    st: int,
    rom_raw: str,
    rs_chars: dict[tuple[int, int], list[str]],
    tsv_1926: dict[str, list[str]],
    core_chars: dict[str, dict],
) -> list[dict[str, object]]:
    cands = rs_chars.get((rad, st), [])
    _rom_parts = rom_raw.split(",")[0].split() if rom_raw else []
    first_rom = _rom_parts[0] if _rom_parts else ""
    t_on = rey_onset_group(first_rom)
    t_co = rey_coda_group(first_rom)
    t_vw = rey_vowel_group(first_rom)
    scored = []
    for c in cands:
        cp = ord(c)
        in_1926 = c in tsv_1926
        in_core = c in core_chars
        on_match = False
        co_match = False
        vw_match = False
        if in_1926 and t_on:
            for p in tsv_1926[c]:
                if ipa_onset_group(p) == t_on:
                    on_match = True
                    if ipa_coda_group(p) == t_co:
                        co_match = True
                    if t_vw and ipa_vowel_group(p) == t_vw:
                        vw_match = True
        elif in_core and t_on:
            for p in core_chars[c].get("r", {}).get("meixian", []):
                if rey_onset_group(p) == t_on:
                    on_match = True
                    if rey_coda_group(p) == t_co:
                        co_match = True
                    if t_vw and rey_vowel_group(p) == t_vw:
                        vw_match = True
        score = (
            (100 if on_match else 0)
            + (60 if co_match else 0)
            + (35 if vw_match else 0)
            + (30 if in_1926 else 0)
            + (15 if in_core else 0)
            + (8 if cp <= 0x9FFF else 0)
        )
        scored.append((score, -cp, c, on_match, co_match, vw_match, in_1926, in_core))
    scored.sort(reverse=True)
    return [
        {
            "char": c,
            "score": s,
            "onset_match": om,
            "coda_match": cm,
            "vowel_match": vm,
            "in_1926": i26,
            "in_core": ic,
        }
        for s, _, c, om, cm, vm, i26, ic in scored[:5]
    ]

def is_same_head_prefix(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) < 8 or len(b) < 8:
        return False
    na = strip_diacritics(a[:10]).lower().replace(" ", "")
    nb = strip_diacritics(b[:10]).lower().replace(" ", "")
    return len(na) >= 6 and na[:6] == nb[:6] and (a[0] == b[0] or (a[0] in "|「" and b[0] in "|「"))

def normalize_latex_superscripts(line: str) -> tuple[str, list[str]]:
    sup_vals: list[str] = []
    def repl(m: re.Match[str]) -> str:
        val = m.group(1).replace(" ", "")
        sup_vals.append(val)
        return f" {val} "
    cleaned = LATEX_SUP_RE.sub(repl, line)
    return re.sub(r" {2,}", " ", cleaned).strip(), sup_vals

def normalize_ditto_line(line: str) -> tuple[str, list[str]]:
    flags: list[str] = []
    s = line.strip()
    if s.startswith("•"):
        s = s[1:].strip()
    if s.startswith("「") and len(s) > 1 and HAN_RE.match(s[1]):
        s = "| " + s[1:]
        flags.append("ditto_corner_bracket")
    elif s.startswith(("!", "！")) and len(s) > 1 and (s[1] == " " or HAN_RE.match(s[1])):
        s = "| " + s[1:].lstrip()
        flags.append("ditto_bang")
    elif re.match(r"^I\s+[\u3400-\u9fff]", s):
        s = "| " + s[2:]
        flags.append("ditto_I")
    if "丨" in s:
        s = s.replace("丨", "|")
        flags.append("ditto_box_bar")
    return s, flags

FR_PLAIN_STOP = {
    "le", "la", "les", "un", "une", "des", "de", "du", "et", "ne",
    "pas", "se", "il", "elle", "ils", "on", "ce", "cette", "ces", "mon",
    "ton", "son", "ma", "ta", "sa", "mes", "nos", "vos", "leur", "pour",
    "dans", "sur", "avec", "sans", "par", "en", "au", "aux", "qui", "que",
    "quoi", "est", "sont", "avoir", "faire", "aller", "mettre", "donner",
    "prendre", "dire", "voir", "petit", "grand", "bon", "mauvais", "plus",
    "tout", "tous", "je", "tu", "nous", "vous", "si", "quand", "comme",
    "chez", "vers", "entre", "sous", "avant", "devenir", "porter", "rester",
    "tomber", "ouvrir", "fermer", "manger", "boire", "marcher", "courir",
    "dormir", "payer", "nom", "ville", "pays", "homme", "femme", "enfant",
    "dieu", "sein", "tete", "produire", "suffixe", "particule", "prefixe",
    "idem", "meme", "sens", "ainsi", "aussi", "bien", "mal", "trop", "peu",
    "tres", "pres", "deja", "cote", "autre", "meme", "chose", "temps", "jour",
    "nuit", "eau", "feu", "terre", "ciel", "roi", "chef", "bois", "main",
    "pied", "oeil", "yeux", "coeur", "mort", "vie", "mot", "lieu", "peuple",
    "gens", "fils", "fille", "frere", "soeur", "ami", "maison", "porte",
    "rue", "mont", "fleur", "arbre", "fruit", "vin", "riz", "pain", "sel",
    "or", "fer", "pierre", "vent", "pluie", "froid", "chaud", "blanc", "noir",
    "rouge", "vert", "bleu", "jaune", "haut", "bas", "long", "court", "fort",
    "doux", "dur", "plein", "vide", "vrai", "faux", "seul", "quel", "dont",
    "ni", "car", "mais", "donc", "oui", "non", "très", "près", "déjà", "côté",
    "être", "été", "où", "à", "c'est", "n'est", "d'un", "l'on", "qu'on",
    "fig", "litt", "fam", "ex", "cf", "v", "p", "etc",
}

FR_ACCENTED_STOP = {
    "à", "où", "être", "été", "très", "près", "déjà", "côté", "côte",
    "même", "mère", "père", "tête", "bête", "fête", "espèce", "âge", "âme",
    "île", "rôle", "rêve", "rêver", "réver", "réparer", "employé", "après",
    "gâter", "fâcher", "bâton", "pâle", "mâle", "zèle", "épée", "étoile",
    "école", "église", "état", "étang", "étroit", "éviter", "élevé", "élever",
    "c'est", "élégant", "écouter", "écrire", "étoffe", "épais", "époux",
    "épouse", "étude", "étudier", "étrange", "étranger", "général", "géant",
    "intérêt", "léger", "mêler", "méditer", "négliger", "obéir", "ôté",
    "ôter", "pêcher", "péché", "pécher", "pénétrer", "péril", "pièce",
    "piège", "plâtre", "poète", "prêcher", "préférer", "préparer", "prêter",
    "prière", "règlement", "régner", "réel", "réunir", "réussir", "rivière",
    "sévère", "siège", "sûr", "tâche", "ténèbres", "théâtre", "vêtement",
}

FR_ELISION_PREFIXES = ("l'", "d'", "s'", "qu'", "j'", "n'", "c'")

REY_VALID_SHAPE_RE = re.compile(
    r"^(?:tch'|t'ch|t'j|t's|ts'|tch|tj|ts|tz|ch|gn|ng|p'|t'|k'|[ptkmnlfvshywv])?"
    r"(?:[aeiouy]{1,4}|mg|ng|m|n)"
    r"(?:ng|[mnptck])?$"
)

def _clean_tok_keep_acc(tok: str) -> str:
    return tok.replace("\u0358", "").translate(REY_PLAIN_MAP).strip(".,;:·•—–()[]\"?!«»").rstrip("'*")

def _is_rey_syl_core(tok: str, allow_upper: bool = False, ignore_stop: bool = False) -> tuple[bool, bool]:
    """Returns (is_valid, blocked_only_by_stopword)."""
    raw_stripped = tok.strip(".,;:·•—–()[]\"?!«»").replace("\u0358", "")
    if not raw_stripped:
        return False, False
    if not allow_upper and raw_stripped[0].isupper() and raw_stripped.lower() not in OCR_REY_EXACT_MAP:
        return False, False
    clean = _normalize_ocr_rey_tok(raw_stripped)
    if not clean:
        return False, False
    if not allow_upper and clean[0].isupper():
        return False, False
    low_acc = clean.lower()
    blocked_stop = False
    if low_acc in FR_ACCENTED_STOP:
        if not ignore_stop:
            return False, True
        blocked_stop = True
    has_diac = any(unicodedata.category(c) == "Mn" for c in unicodedata.normalize("NFD", low_acc))
    if not has_diac and low_acc in FR_PLAIN_STOP:
        if not ignore_stop:
            return False, True
        blocked_stop = True
    plain = strip_diacritics(clean).lower()
    if plain.startswith(FR_ELISION_PREFIXES):
        return False, False
    if len(plain) >= 6 and plain.endswith(("er", "ir", "re", "ment", "tion", "eur", "eux", "ique", "able")):
        return False, False
    if not re.match(r"^[a-z'\-]{1,9}$", plain):
        return False, False
    if re.search(r"[bdgjqxw]{2}", plain):
        return False, False
    shape = plain.replace("-", "")
    if shape in {"mg", "ng", "m", "n"}:
        return True, blocked_stop
    if shape.endswith("nn"):
        shape = shape[:-1]
    if shape.startswith("t'") and shape[2:] in {"i", "e", "a", "o", "u"}:
        return True, blocked_stop
    if re.match(r"^(?:tch'|t'ch|t'j|t's|ts'|tch|tj|ts|tz|ch|gn|ng|p'|t'|k'|[ptkmnlfvshywjrcz])?[aeiouy]{1,4}(?:ng|[mnptck])?$", shape):
        if shape.startswith(("b", "d", "q", "r", "x")) and not has_diac:
            return False, False
        if shape.startswith("g") and not shape.startswith(("gn",)):
            return False, False
        if shape.endswith(("b", "d", "f", "h", "j", "l", "r", "s", "v", "w", "x", "z")):
            return False, False
        return True, blocked_stop
    return False, False

def is_rey_syllable_token(tok: str, allow_upper: bool = False) -> bool:
    ok, _ = _is_rey_syl_core(tok, allow_upper=allow_upper, ignore_stop=False)
    return ok

def _stopword_matches_char_phonology(
    tok: str,
    ch: str,
    tsv_1926_hpp: dict[str, list[str]] | None,
    mx_hpp: dict[str, list[str]] | None,
) -> bool:
    base, _ = rey_syl_to_hpp_rule(tok)
    if not base:
        return False
    r_on, r_rm = _hpp_onset_rime(base)
    r_co = _hpp_coda_key(base)
    cands: list[str] = []
    if tsv_1926_hpp:
        cands.extend(tsv_1926_hpp.get(ch, []))
    if mx_hpp:
        cands.extend(re.sub(r"\*.*$", "", x) for x in mx_hpp.get(ch, []))
    for c in cands:
        cb, _ = _split_hpp_bt(c)
        if cb == base or _is_close_ocr_base(base, cb, is_headword=False):
            return True
        c_on, c_rm = _hpp_onset_rime(cb)
        if r_on == c_on and _hpp_coda_key(cb) == r_co and (r_rm[:1] == c_rm[:1]):
            return True
    return False

def _tok_could_be_rey_lookahead(tok: str) -> bool:
    if re.match(r"^[1-9]$", tok.strip(".,;:·•")):
        return True
    parts = _split_hyphenated_rey_tok(tok)
    if parts:
        return all(_is_rey_syl_core(p, ignore_stop=True)[0] for p in parts)
    ok, blocked_stop = _is_rey_syl_core(tok, ignore_stop=False)
    if ok:
        return True
    return blocked_stop and _clean_tok_keep_acc(tok).lower() in {"le", "la", "si", "se", "en", "on", "ni", "ma", "sa", "ta"}

def _is_parenthetical_rey_group(tokens: list[str], start: int) -> int | None:
    """If tokens[start:] starts with a short parenthetical Rey alternate like `(ou hí)`, `(mǧ oí)`,
    `(pour nî)`, `(vulg. ýt chīn)`, or `(ou 別 poun)`, return the inclusive end index; otherwise None."""
    if start >= len(tokens) or not tokens[start].startswith("("):
        return None
    end = None
    for j in range(start, min(len(tokens), start + 6)):
        if ")" in tokens[j]:
            end = j
            break
    if end is None:
        return None
    group_str = " ".join(tokens[start : end + 1])
    if CROSS_REF_RE.search(group_str) or STANDALONE_CITE_RE.match(group_str) or CITATION_RE.search(group_str):
        return None
    inner_toks = [t.strip("().,;:·•") for t in tokens[start : end + 1]]
    inner_toks = [t for t in inner_toks if t]
    if not inner_toks:
        return None
    for k, it in enumerate(inner_toks):
        low = _clean_tok_keep_acc(it).lower()
        if k == 0 and low in {"ou", "pour", "vulg", "vulg.", "p", "p."}:
            continue
        if low == "ou" or HAN_RE.fullmatch(it):
            continue
        if not is_rey_syllable_token(it, allow_upper=(k == 0 and False)):
            return None
    return end

def extract_rom_and_gloss(
    rest: str,
    expected_syls: int | None = None,
    han_chars: list[str] | None = None,
    tsv_1926_hpp: dict[str, list[str]] | None = None,
    mx_hpp: dict[str, list[str]] | None = None,
) -> tuple[str, str]:
    rest = rest.strip()
    if not rest:
        return "", ""
    tokens = rest.split()
    rom_toks: list[str] = []
    counted_syls = 0
    ou_skip_budget = 0
    gloss_idx = len(tokens)
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # Skip stray OCR tone digits like `ke͘ 5`, `le͘ 2` when still short of expected syllables
        if (
            expected_syls is not None
            and counted_syls < expected_syls
            and i > 0
            and re.match(r"^[1-9]$", tok.strip(".,;:·•"))
            and i + 1 < len(tokens)
            and _tok_could_be_rey_lookahead(tokens[i + 1])
        ):
            i += 1
            continue

        clean = _clean_tok_keep_acc(tok)
        if not clean:
            i += 1
            continue
        low_acc = clean.lower()

        # Parenthetical Rey alternate/etymology: `(ou hí)`, `(ou chǔt ê·)`, `(mǧ oí)`, `(pour nî)`, `(vulg. ...)`
        if tok.startswith("(") and (i > 0 or (expected_syls is not None and counted_syls < expected_syls)):
            pend = _is_parenthetical_rey_group(tokens, i)
            if pend is not None:
                rom_toks.extend(tokens[i : pend + 1])
                i = pend + 1
                continue
            if i > 0:
                gloss_idx = i
                break

        # Inline alternate syntax: `ou <ReySyl>` (e.g. `fât ou pôt moing`, `yt ké ou yt tchâc äng`)
        if i > 0 and low_acc == "ou" and i + 1 < len(tokens) and is_rey_syllable_token(tokens[i + 1]):
            rom_toks.append(tok)
            if expected_syls is not None and counted_syls >= expected_syls:
                ou_skip_budget = expected_syls
            else:
                ou_skip_budget = 1
            i += 1
            continue

        if expected_syls is not None and counted_syls >= expected_syls and ou_skip_budget <= 0:
            gloss_idx = i
            break

        # Hyphenated 2-syllable Rey tokens (e.g. `p'êt-le͘`, `tèn-ê·`, `ts'ā-le͘`, `têt-le͘`)
        hy_parts = _split_hyphenated_rey_tok(tok)
        if hy_parts and all(_is_rey_syl_core(p, allow_upper=(i == 0 and k == 0), ignore_stop=True)[0] for k, p in enumerate(hy_parts)):
            if expected_syls is None or counted_syls + len(hy_parts) <= expected_syls + 1 or ou_skip_budget > 0:
                rom_toks.append(tok)
                if ou_skip_budget > 0:
                    ou_skip_budget -= len(hy_parts)
                else:
                    counted_syls += len(hy_parts)
                i += 1
                continue

        # Leading `'` on OCR-garbled syllable like `'moŭt` when still short of expected syllables
        if (
            expected_syls is not None
            and counted_syls < expected_syls
            and tok.startswith("'")
            and len(tok) >= 3
            and not tok.lower().startswith(FR_ELISION_PREFIXES)
            and _is_rey_syl_core(tok[1:], allow_upper=(i == 0), ignore_stop=False)[0]
        ):
            rom_toks.append(tok[1:])
            if ou_skip_budget > 0:
                ou_skip_budget -= 1
            else:
                counted_syls += 1
            i += 1
            continue

        # OCR-split aspirated onset token (`t' eou` -> `t'eou`, `ts' iaô` -> `ts'iaô`, `k ōn` -> `kōn`)
        if (
            expected_syls is not None
            and counted_syls < expected_syls
            and re.match(r"^(?:tch'|ts'|p'|t'|k'|t|p|k|ts)$", tok.replace("’", "'"), re.I)
            and i + 1 < len(tokens)
            and _is_rey_syl_core(tok + tokens[i + 1], allow_upper=(i == 0), ignore_stop=True)[0]
        ):
            rom_toks.append(tok + tokens[i + 1])
            if ou_skip_budget > 0:
                ou_skip_budget -= 1
            else:
                counted_syls += 1
            i += 2
            continue

        ok, blocked_stop = _is_rey_syl_core(tok, allow_upper=(i == 0), ignore_stop=False)
        if not ok:
            # Phonology-guided stopword bypass when we still owe expected syllables
            if blocked_stop and expected_syls is not None and counted_syls < expected_syls:
                if low_acc in {"pour", "dans", "avec", "sans", "chez", "entre", "sous", "comme", "apres", "après", "avant", "vers", "par", "sur", "est", "sont", "avoir", "faire", "aller", "plus", "tout", "tous", "tres", "très", "bien", "mal", "trop", "peu", "qui", "que", "quoi", "dont", "car", "mais", "donc", "oui", "non", "elle", "elles", "ils", "nous", "vous", "ce", "cette", "ces", "mon", "ton", "son", "des", "du", "un", "une", "de", "et"}:
                    gloss_idx = i
                    break
                nxt_is_rey = (i + 1 < len(tokens)) and _tok_could_be_rey_lookahead(tokens[i + 1])
                ph_ok = False
                if han_chars and counted_syls < len(han_chars):
                    ph_ok = _stopword_matches_char_phonology(tok, han_chars[counted_syls], tsv_1926_hpp, mx_hpp)
                # Avoid consuming obvious French clause starters like `il n'`, `le <fr>`, `les <fr>`
                nxt_raw = tokens[i + 1].lower() if i + 1 < len(tokens) else ""
                is_fr_starter = (low_acc in {"il", "elle", "ils", "on"} and nxt_raw.startswith(("n'", "ne", "est", "s'", "a ", "y"))) or (low_acc == "les" and not nxt_is_rey)
                if (ph_ok or nxt_is_rey) and not is_fr_starter:
                    rom_toks.append(tok)
                    if ou_skip_budget > 0:
                        ou_skip_budget -= 1
                    else:
                        counted_syls += 1
                    i += 1
                    continue
            gloss_idx = i
            break

        rom_toks.append(tok)
        if ou_skip_budget > 0:
            ou_skip_budget -= 1
        else:
            counted_syls += 1

        # End romanization after punctuation-terminated token only when followed by capitalized French gloss
        if tok.endswith((",", ".", ";", ":")):
            if i + 1 < len(tokens):
                nxt_clean = _clean_tok_keep_acc(tokens[i + 1])
                if nxt_clean and nxt_clean[0].isupper():
                    gloss_idx = i + 1
                    break
        i += 1

    # Also skip trailing stray OCR digit right before the French gloss when exact syllable count is met
    while gloss_idx < len(tokens) and expected_syls is not None and counted_syls >= expected_syls and re.match(r"^[1-9]$", tokens[gloss_idx].strip(".,;:·•")):
        gloss_idx += 1

    rom_raw = " ".join(rom_toks).strip(" ,;.")
    gloss_raw = " ".join(tokens[gloss_idx:]).strip()
    return rom_raw, gloss_raw

def split_headword_rom_gloss(rest: str) -> tuple[str, str, list[str]]:
    """Extracts (V. ...) cross-refs BEFORE splitting romanization from French gloss."""
    cross_refs: list[str] = []
    # Strip leading IDS glyph decomposition fragments like `⿱𠂟目 k’ón. Regarder...`
    cleaned_rest = re.sub(r"^[\u2ff0-\u2fff" + HAN_CHAR_CLS + r"]{1,6}\s+(?=[A-Za-zÀ-ÿ])", "", rest.strip())
    m = re.match(
        r"^([A-Za-zÀ-ÿ'’`·\s,\-]{1,36}?)(?:\s*\.\s*|\s+)((?:\(\s*V[.,][^)]*\)\s*[.,]?\s*)+)(.*)$",
        cleaned_rest,
    )
    if m:
        rom_raw = m.group(1).strip(" ,;.")
        for xm in CROSS_REF_RE.finditer(m.group(2)):
            cross_refs.append(xm.group(1).strip(" ."))
        gloss_raw = m.group(3).strip(" .")
        if gloss_raw:
            gloss_raw = gloss_raw + "." if not gloss_raw.endswith((".", "!", "?", ")", "…")) else gloss_raw
        return rom_raw, gloss_raw, cross_refs

    # Handle `<Rom1>[, <Rom2>] <CapFrenchGloss>` with or without period right after romanization
    m_dot = re.match(
        r"^([A-Za-zÀ-ÿ'’`\-]{1,10}(?:\s*,\s*[A-Za-zÀ-ÿ'’`\-]{1,10}){0,2})\.\s*(.*)$",
        cleaned_rest,
    )
    if m_dot:
        rom_raw = m_dot.group(1).strip(" ,;.")
        gloss_raw = m_dot.group(2).strip()
    else:
        m_cap = re.match(
            r"^([A-Za-zÀ-ÿ'’`\-]{1,10}(?:\s*,\s*[A-Za-zÀ-ÿ'’`\-]{1,10}){0,2})\s+([A-ZÂÀÁÄÃĀĂÉÈÊËÍÌÎÏÓÒÔÖÕÚÙÛÜ].*)$",
            cleaned_rest,
        )
        if m_cap:
            rom_raw = m_cap.group(1).strip(" ,;.")
            gloss_raw = m_cap.group(2).strip()
        else:
            rom_raw, gloss_raw = extract_rom_and_gloss(cleaned_rest)
    for xm in CROSS_REF_RE.finditer(gloss_raw):
        val = xm.group(1).strip(" .")
        if val not in cross_refs:
            cross_refs.append(val)
    return rom_raw, gloss_raw, cross_refs

def generate_modern_keys(hak: str) -> list[str]:
    if not hak:
        return []
    keys = {hak}
    mapped = "".join(MODERN_CHAR_MAP.get(c, c) for c in hak)
    if mapped != hak:
        keys.add(mapped)
    if "個" in hak:
        keys.add(hak.replace("個", "个"))
    if "个" in hak:
        keys.add(hak.replace("个", "個"))
    if "我" in hak:
        keys.add(hak.replace("我", "𠊎"))
    if "裡" in hak:
        keys.add(hak.replace("裡", "咧"))
        keys.add(hak.replace("裡", "哩"))
    if "帛" in hak:
        keys.add(hak.replace("帛", "撇"))
    if "噌" in hak:
        keys.add(hak.replace("噌", "會"))
    if "麼" in hak:
        keys.add(hak.replace("麼", "冇"))
    if "咁" in hak:
        keys.add(hak.replace("咁", "恁"))
    if "別" in hak:
        keys.add(hak.replace("別", "畀"))
        keys.add(hak.replace("別", "分"))
    if hak.endswith("子") and len(hak) >= 2:
        keys.add(hak[:-1] + "仔")
    return sorted(keys)

def parse_subentry_segments(
    line: str,
    hw: dict[str, object],
    scan: int,
    book_page: int | None,
    tsv_1926_hpp: dict[str, list[str]] | None = None,
    mx_hpp: dict[str, list[str]] | None = None,
) -> list[dict[str, object]]:
    s, init_flags = normalize_ditto_line(line)
    if not s or not (HAN_RE.search(s) or "|" in s):
        return []
    hw_char = str(hw["char"])
    _hw_parts = str(hw["rom_raw"]).split(",")[0].split() if hw["rom_raw"] else []
    hw_rom_norm = rey_norm_syl(_hw_parts[0] if _hw_parts else "")

    # Split multi-entry lines, but NEVER right after `ou`, `(ou`, or `pour`
    raw_chunks = re.split(
        rf"(?<=[a-zà-ÿA-ZÀ-ÿ'’`\.])\s+(?=[|{HAN_CHAR_CLS}](?:\s*[{HAN_CHAR_CLS}|])*\s+[a-zà-ÿA-ZÀ-ÿ'’`])",
        s,
    )
    merged_chunks: list[str] = []
    for ch_c in raw_chunks:
        ch_c = ch_c.strip()
        if not ch_c:
            continue
        if merged_chunks and re.search(r"(?:^|\s)(?:\(?ou\)?|pour)\s*$", merged_chunks[-1], re.I):
            merged_chunks[-1] = f"{merged_chunks[-1]} {ch_c}"
        else:
            merged_chunks.append(ch_c)
    parts = merged_chunks if len(merged_chunks) > 1 else [s]

    parsed_triples: list[tuple[str, str, str, list[str]]] = []
    for ch_s in parts:
        flags = list(init_flags)
        m_pair = re.match(
            rf"^([{HAN_CHAR_CLS}|]+)\s+\(?ou\)?\s+([{HAN_CHAR_CLS}|]+)\)?\s+([A-Za-zÀ-ÿ'’`Ṣṝṅǰḫṗǧṡſẕṕṯꝝ(].*)$",
            ch_s,
            re.I,
        )
        if m_pair:
            h1 = re.sub(r"\s+", "", m_pair.group(1)).strip("·・")
            h2 = re.sub(r"\s+", "", m_pair.group(2)).strip("·・")
            rest_pair = m_pair.group(3)
            cap1 = len(re.findall(rf"[|{HAN_CHAR_CLS}]", h1))
            cap2 = len(re.findall(rf"[|{HAN_CHAR_CLS}]", h2))
            h1_exp = HAN_RE.findall(h1.replace("|", hw_char) if hw_char != "?" else h1)
            rom_all, gloss_all = extract_rom_and_gloss(
                rest_pair, expected_syls=max(cap1, cap2) + 1,
                han_chars=h1_exp, tsv_1926_hpp=tsv_1926_hpp, mx_hpp=mx_hpp,
            )
            ou_split = re.split(r"\s+\(?ou\)?\s+", rom_all, maxsplit=1, flags=re.I)
            if len(ou_split) == 2:
                r1, r2 = ou_split[0].strip(" ,;."), ou_split[1].strip(" ,;.")
                if r1.lower().strip("() ") not in {"", "ou", "pour"}:
                    parsed_triples.append((h1, r1, gloss_all, flags + ["paired_variant"]))
                if r2.lower().strip("() ") not in {"", "ou", "pour"}:
                    parsed_triples.append((h2, r2, gloss_all, flags + ["paired_variant"]))
                continue

        m = re.match(rf"^([|{HAN_CHAR_CLS}\s·・]+?)\s*([A-Za-zÀ-ÿ'’`Ṣṝṅǰḫṗǧṡſẕṕṯꝝ(].*)$", ch_s)
        if not m:
            continue
        hak_raw = re.sub(r"\s+", "", m.group(1)).strip("·・")
        if not hak_raw:
            continue
        han_or_pipe = len(re.findall(rf"[|{HAN_CHAR_CLS}]", hak_raw))
        expected_syls = han_or_pipe if "|" in hak_raw else (han_or_pipe + 1 if 1 <= han_or_pipe <= 4 else han_or_pipe)
        h_chars_for_align = HAN_RE.findall(hak_raw.replace("|", hw_char) if hw_char != "?" else hak_raw)
        rom_raw, gloss_raw = extract_rom_and_gloss(
            m.group(2), expected_syls=expected_syls,
            han_chars=h_chars_for_align, tsv_1926_hpp=tsv_1926_hpp, mx_hpp=mx_hpp,
        )
        if not rom_raw or rom_raw.lower().strip("() ") in {"ou", "pour"}:
            continue
        parsed_triples.append((hak_raw, rom_raw, gloss_raw, flags))

    if not parsed_triples:
        return []

    last_gloss = parsed_triples[-1][2]
    results: list[dict[str, object]] = []
    for hak_raw, rom_raw, gloss_raw, flags in parsed_triples:
        if not gloss_raw and last_gloss and len(parsed_triples) > 1:
            gloss_raw = last_gloss
            flags.append("shared_gloss")

        rom_syls = [rey_norm_syl(t) for t in rom_raw.split() if rey_norm_syl(t)]
        han_count = len(HAN_RE.findall(hak_raw))
        hak_with_ditto = hak_raw
        if "|" not in hak_raw and hw_char != "?" and 1 <= han_count <= 4 and len(rom_syls) == han_count + 1:
            if hw_rom_norm and rey_onset_group(rom_syls[0]) == rey_onset_group(hw_rom_norm):
                hak_with_ditto = "|" + hak_raw
                flags.append("dropped_pipe_inferred")

        hak_expanded = hak_with_ditto.replace("|", hw_char) if hw_char != "?" else hak_with_ditto
        exp_len = len(HAN_RE.findall(hak_expanded))
        if exp_len < 1 or exp_len > 40:
            continue

        cites = [m.group(1).strip() for m in CITATION_RE.finditer(gloss_raw)]
        register = "literary" if cites else "colloquial"
        if exp_len == 1:
            kind = "note"
        elif 2 <= exp_len <= 4 and not CLAUSE_PUNCT_RE.search(hak_expanded):
            kind = "compound"
        else:
            kind = "sentence"

        results.append({
            "headword_id": hw["id"],
            "headword": hw_char,
            "scan": scan,
            "book_page": book_page,
            "kind": kind,
            "register": register,
            "citation_tags": cites,
            "hak_raw": hak_raw,
            "hak_expanded": hak_expanded,
            "hak_modern_keys": generate_modern_keys(hak_expanded),
            "rom_raw": rom_raw,
            "gloss_lang": "fr",
            "gloss_raw": gloss_raw,
            "ocr_flags": flags,
        })
    return results

def is_pure_variant_hw_line(rest: str) -> bool:
    """True for wrapped variant-only lines like `夢36,11 夢140,9 夢109,11 夢36,11`."""
    rem = rest.strip()
    while True:
        vm = re.match(rf"^([{HAN_CHAR_CLS}])[.\-·]?\s*(\d{{1,3}})\s*,\s*(\d{{1,2}})\b", rem)
        if not vm:
            break
        rem = rem[vm.end():].strip()
    return rem == ""

def load_corrections(path: Path | None) -> tuple[list[tuple[str, re.Pattern[str], str]], dict[tuple[str, int, str, int], dict[str, str]]]:
    """Load optional corrections.tsv:
      kind=char_syl_ocr: wrong_char, pattern=hpp_syl_regex, to_val=correct_char
      kind=entry_patch:  key=title|sense_idx|sub_kind|sub_idx (sub_kind in sense|ex|litEx), field=h|r|g, to_val=...
    """
    char_rules: list[tuple[str, re.Pattern[str], str]] = []
    entry_patches: dict[tuple[str, int, str, int], dict[str, str]] = defaultdict(dict)
    if not path or not path.exists():
        return char_rules, entry_patches
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        parts = raw.split("\t")
        if parts[0] == "kind":
            continue
        if len(parts) < 6:
            continue
        kind, key, field, _from_val, to_val, pat = parts[0].strip(), parts[1].strip(), parts[2].strip(), parts[3], parts[4], parts[5].strip()
        if kind == "char_syl_ocr" and len(key) == 1 and to_val.strip():
            char_rules.append((key, re.compile(pat or r".*"), to_val.strip()))
        elif kind == "entry_patch" and field in {"h", "r", "g"}:
            kparts = key.split("|")
            if len(kparts) == 4:
                title, si_s, skind, idx_s = kparts
                entry_patches[(title, int(si_s), skind, int(idx_s))][field] = to_val
    return char_rules, entry_patches


def load_entry_drops(path: Path | None) -> set[tuple[str, int, str, int]]:
    """Load optional `kind=entry_drop` rows (key=`title|sense_idx|sub_kind|sub_idx`)."""
    drops: set[tuple[str, int, str, int]] = set()
    if not path or not path.exists():
        return drops
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        parts = raw.split("\t")
        if len(parts) < 2 or parts[0].strip() != "entry_drop":
            continue
        kparts = parts[1].strip().split("|")
        if len(kparts) == 4:
            title, si_s, skind, idx_s = kparts
            if skind in {"sense", "ex", "litEx"}:
                drops.add((title, int(si_s), skind, int(idx_s)))
    return drops


def apply_char_syl_corrections(
    hak: str,
    hpp: str,
    char_rules: list[tuple[str, re.Pattern[str], str]],
) -> tuple[str, bool]:
    if not char_rules or not hak or not hpp:
        return hak, False
    han_chars = HAN_RE.findall(hak)
    first_alt = hpp.split("/")[0].strip()
    syls = [x for x in first_alt.split() if x]
    if len(han_chars) != len(syls) or len(han_chars) == 0:
        return hak, False
    changed = False
    new_han = list(han_chars)
    for idx, (ch, sy) in enumerate(zip(han_chars, syls)):
        for wrong_ch, sy_re, corr_ch in char_rules:
            if ch == wrong_ch and sy_re.match(sy):
                new_han[idx] = corr_ch
                changed = True
                break
    if not changed:
        return hak, False
    # Reconstruct preserving any non-Han punctuation
    it = iter(new_han)
    rebuilt = HAN_RE.sub(lambda _m: next(it), hak)
    return rebuilt, True


def main() -> None:
    global MD_PATH, UNIHAN_IRG, TSV_1926, CORE_CHARS_PATH, OPENHAKKA_DATA, HIST_LEX_DIR, OUT_DIR
    ap = argparse.ArgumentParser(description="Parse Rey (1926) OCR Markdown and emit structured H++ bundle.")
    ap.add_argument("--md", required=True, type=Path, help="Path to Rey 1926 OCR Markdown source")
    ap.add_argument("--unihan", required=True, type=Path, help="Path to Unihan_IRGSources.txt")
    ap.add_argument("--tsv1926", required=True, type=Path, help="Path to 1926綜合.tsv")
    ap.add_argument("--core-chars", required=True, type=Path, help="Path to OpenHakka core_chars.json")
    ap.add_argument("--search-dir", type=Path, default=None, help="Optional dir containing search_core.json/search_extended.json/review_queue.json")
    ap.add_argument("--corrections", type=Path, default=None, help="Optional corrections.tsv for char_syl_ocr and entry_patch rules")
    ap.add_argument("--out-dir", type=Path, default=Path("data/rey1926"), help="Output directory for rey1926.json.gz, ocr_issues.jsonl.gz, stats.json")
    ap.add_argument("--version", default="0.3.0", help="Release bundle version string")
    ap.add_argument("--export-shards-dir", type=Path, default=None, help="Optional dir to also write 256 FNV-1a shards (x000..x255.json)")
    args = ap.parse_args()
    char_rules, entry_patches = load_corrections(args.corrections)
    entry_drops = load_entry_drops(args.corrections)
    if char_rules or entry_patches or entry_drops:
        print(f"Loaded corrections: {len(char_rules)} char_syl_ocr rules, {len(entry_patches)} entry_patch targets, {len(entry_drops)} entry_drop targets")

    MD_PATH = args.md
    UNIHAN_IRG = args.unihan
    TSV_1926 = args.tsv1926
    CORE_CHARS_PATH = args.core_chars
    OPENHAKKA_DATA = args.search_dir
    HIST_LEX_DIR = args.export_shards_dir
    OUT_DIR = args.out_dir
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("Loading Unihan, 1926綜合.tsv, and OpenHakka indexes...")
    char_rs, rs_chars = load_unihan_rs()
    tsv_1926 = load_1926_tsv()
    tsv_1926_hpp: dict[str, list[str]] = {}
    for ch_k, ipas in tsv_1926.items():
        conv_list: list[str] = []
        for ipa in ipas:
            h_s = ipa_1926_to_hpp(ipa)
            if h_s and h_s not in conv_list:
                conv_list.append(h_s)
        if conv_list:
            tsv_1926_hpp[ch_k] = conv_list
    core_chars: dict[str, dict] = json.loads(CORE_CHARS_PATH.read_text(encoding="utf-8"))
    mx_hpp: dict[str, list[str]] = {
        ch_k: list(rec.get("r", {}).get("meixian", []))
        for ch_k, rec in core_chars.items()
        if rec.get("r", {}).get("meixian")
    }
    if OPENHAKKA_DATA and (OPENHAKKA_DATA / "search_core.json").exists():
        search_core = json.loads((OPENHAKKA_DATA / "search_core.json").read_text(encoding="utf-8"))
        search_ext = json.loads((OPENHAKKA_DATA / "search_extended.json").read_text(encoding="utf-8"))
        review_q = json.loads((OPENHAKKA_DATA / "review_queue.json").read_text(encoding="utf-8"))
    else:
        search_core, search_ext, review_q = [], [], {"items": []}

    oh_word_grade: dict[str, str] = {}
    for row in search_core + search_ext:
        w, simp, _, _, _, g = row[0], row[1], row[2], row[3], row[4], row[5]
        oh_word_grade[w] = g
        if simp and simp not in oh_word_grade:
            oh_word_grade[simp] = g
    review_words = {it["w"] for it in review_q.get("items", [])}

    print("Parsing Rey 1926 OCR Markdown (v2)...")
    raw_lines = MD_PATH.read_text(encoding="utf-8").splitlines()

    # Pre-pass: strip inline scan markers cleanly per line and merge LaTeX superscript continuations
    # & wrapped variant-only headword lines (e.g. `夢36,11 夢140,9 ...` + `36,8 Móung...`).
    pre_items: list[tuple[int, int, str, bool]] = []  # (lineno, scan_after, clean_text, had_latex_sup)
    scan_cur = 41
    for lineno in range(1089, 80400):
        raw = raw_lines[lineno - 1]
        found_scans = [int(m.group(1)) for m in SCAN_RE.finditer(raw)]
        had_sup = "$ ^{" in raw or "$^{" in raw
        text, _ = normalize_latex_superscripts(SCAN_RE.sub("", raw))
        if text:
            pre_items.append((lineno, scan_cur, text, had_sup))
        if found_scans:
            scan_cur = found_scans[-1]

    merged_items: list[tuple[int, int, str]] = []
    i = 0
    joined_latex = 0
    joined_wrapped_hw = 0
    while i < len(pre_items):
        lineno, sc, line, had_sup = pre_items[i]
        # Case A: LaTeX superscript headword line (`懷 61 懷 61 襄 145 怀 61,4 Fai. Sein,`) + `16 12 10 l'extérieur de`
        if had_sup and i + 1 < len(pre_items):
            next_line = pre_items[i + 1][2]
            if re.match(r"^(?:\d{1,3}(?:,\d{1,2})?\s+)+[a-zà-ÿ]", next_line):
                m_sup_num = re.match(r"^(\d{1,3})\s+(?:\d{1,3}\s+)*([a-zà-ÿ].*)$", next_line)
                if m_sup_num:
                    st_first = m_sup_num.group(1)
                    fr_tail = m_sup_num.group(2)
                    line = re.sub(
                        rf"^([{HAN_CHAR_CLS}])\s+(\d{{1,3}})\s+",
                        rf"\1 {m_sup_num.group(1) if False else r'\2'},{st_first} ",
                        line,
                        count=1,
                    )
                    line = f"{line} {fr_tail}"
                    joined_latex += 1
                    i += 2
                    merged_items.append((lineno, sc, line))
                    continue

        # Case B: Wrapped variant-only headword line (`夢36,11 夢140,9 夢109,11 夢36,11`) + `36,8 Móung, Móú Rêve...`
        hw_m0 = HW_START_RE.match(line)
        if hw_m0 and is_pure_variant_hw_line(line[hw_m0.end():]) and i + 1 < len(pre_items):
            next_line = pre_items[i + 1][2]
            if re.match(r"^\d{1,3}\s*,\s*\d{1,2}\s+[A-ZÂÀÁÄÃĀĂÉÈÊËÍÌÎÏÓÒÔÖÕÚÙÛÜ]", next_line):
                line = f"{line} {next_line}"
                joined_wrapped_hw += 1
                i += 2
                merged_items.append((lineno, sc, line))
                continue

        merged_items.append((lineno, sc, line))
        i += 1

    headwords: list[dict[str, object]] = []
    subentries: list[dict[str, object]] = []
    ocr_issues: list[dict[str, object]] = []

    book_page: int | None = 1
    section_syl = "A"
    current_hw: dict[str, object] | None = None
    prev_clean = ""
    dedup_skipped = 0
    attached_cites = 0

    for lineno, scan, line in merged_items:
        hp = HEADER_PAGE_RE.match(line)
        if hp:
            pg = hp.group(1) or hp.group(2) or hp.group(3)
            if pg and int(pg) <= 1600:
                book_page = int(pg)
            continue
        if SECTION_RE.match(line):
            section_syl = line.replace("’", "'")
            continue

        # Attach standalone citation tag lines like `( V. S. )`
        sc_m = STANDALONE_CITE_RE.match(line)
        if sc_m and subentries and current_hw and subentries[-1]["headword_id"] == current_hw["id"]:
            tag = sc_m.group(1).strip()
            tags_list = subentries[-1]["citation_tags"]
            assert isinstance(tags_list, list)
            if tag not in tags_list:
                tags_list.append(tag)
            subentries[-1]["register"] = "literary"
            subentries[-1]["gloss_raw"] = (str(subentries[-1]["gloss_raw"]) + " " + line).strip()
            attached_cites += 1
            continue

        if prev_clean and is_same_head_prefix(prev_clean, line):
            dedup_skipped += 1
            continue
        prev_clean = line

        hw_m = HW_START_RE.match(line)
        rad_only_m = None if hw_m else HW_BARE_RAD_RE.match(line)
        miss_m = None if (hw_m or rad_only_m) else HW_MISSING_GLYPH_RE.match(line)

        if hw_m or rad_only_m or miss_m:
            is_euphonic = line.lstrip().startswith("*")
            variants: list[dict[str, object]] = []
            if hw_m:
                ch = hw_m.group(1)
                rad, st = int(hw_m.group(2)), int(hw_m.group(3))
                rest = line[hw_m.end():].strip()
                while True:
                    vm = re.match(rf"^([{HAN_CHAR_CLS}])[.\-·]?\s*(\d{{1,3}})(?:\s*,\s*(\d{{1,2}}))?\b", rest)
                    if vm:
                        variants.append({
                            "char": vm.group(1),
                            "radical": int(vm.group(2)),
                            "strokes": int(vm.group(3)) if vm.group(3) else 0,
                        })
                        rest = rest[vm.end():].strip()
                        continue
                    vm_bare = re.match(r"^(\d{1,3})\s*,\s*(\d{1,2})\b", rest)
                    if vm_bare:
                        rest = rest[vm_bare.end():].strip()
                        continue
                    break
            elif rad_only_m:
                ch = rad_only_m.group(1)
                rad, st = int(rad_only_m.group(2)), 0
                rest = line[rad_only_m.end():].strip()
                while True:
                    vm = re.match(rf"^([{HAN_CHAR_CLS}])[.\-·]?\s*(\d{{1,3}})(?:\s*,\s*(\d{{1,2}}))?\b", rest)
                    if not vm:
                        break
                    variants.append({
                        "char": vm.group(1),
                        "radical": int(vm.group(2)),
                        "strokes": int(vm.group(3)) if vm.group(3) else 0,
                    })
                    rest = rest[vm.end():].strip()
                # Guard: bare-rad match must actually begin with uppercase Rey romanization
                if not re.match(r"^[A-ZÂÀÁÄÃĀĂÉÈÊËÍÌÎÏÓÒÔÖÕÚÙÛÜ]", rest):
                    if current_hw is not None:
                        subentries.extend(parse_subentry_segments(line, current_hw, scan, book_page, tsv_1926_hpp, mx_hpp))
                    continue
            else:
                assert miss_m is not None
                ch = "?"
                rad, st = int(miss_m.group(1)), int(miss_m.group(2))
                rest = (miss_m.group(5) + line[miss_m.end():]).strip()

            rom_raw, gloss_raw, cross_refs = split_headword_rom_gloss(rest)
            hw_id = f"rey1926:s{scan:04d}:L{lineno}"

            rs_status = "ok"
            repair_cands: list[dict[str, object]] = []
            if ch == "?":
                rs_status = "missing_char"
                repair_cands = rank_candidates(rad, st, rom_raw, rs_chars, tsv_1926, core_chars)
                strong_cands = [
                    c for c in repair_cands
                    if c["onset_match"] and c["coda_match"] and c["vowel_match"] and c["in_1926"]
                ]
                if len(strong_cands) == 1:
                    ch = str(strong_cands[0]["char"])
                    rs_status = "recovered_unique"
            else:
                known = char_rs.get(ch, set())
                if (rad, st) in known:
                    rs_status = "ok"
                elif any(r == rad and abs(s - st) <= 1 for r, s in known):
                    rs_status = "stroke_off_by_1"
                elif known:
                    rs_status = "radical_mismatch"
                    repair_cands = rank_candidates(rad, st, rom_raw, rs_chars, tsv_1926, core_chars)
                else:
                    rs_status = "unknown_unihan"

            hw_obj: dict[str, object] = {
                "id": hw_id,
                "source": "rey1926",
                "scan": scan,
                "book_page": book_page,
                "section": section_syl,
                "line": lineno,
                "char": ch,
                "variants": variants,
                "radical": rad,
                "strokes": st,
                "is_euphonic": is_euphonic,
                "rom_raw": rom_raw,
                "cross_refs": cross_refs,
                "gloss_lang": "fr",
                "gloss_raw": gloss_raw,
                "rs_status": rs_status,
            }
            headwords.append(hw_obj)
            current_hw = hw_obj

            if rs_status in {"missing_char", "radical_mismatch", "stroke_off_by_1"}:
                ocr_issues.append({
                    "headword_id": hw_id,
                    "scan": scan,
                    "book_page": book_page,
                    "line": lineno,
                    "issue": rs_status,
                    "char": ch,
                    "radical": rad,
                    "strokes": st,
                    "known_rs": sorted(list(char_rs.get(ch, set()))),
                    "rom_raw": rom_raw,
                    "candidates": repair_cands,
                    "raw_line": line[:160],
                })
        elif current_hw is not None:
            if not HAN_RE.search(line) and not line.startswith("|") and line[0:1].islower():
                if subentries and subentries[-1]["headword_id"] == current_hw["id"]:
                    subentries[-1]["gloss_raw"] = (str(subentries[-1]["gloss_raw"]) + " " + line).strip()
                else:
                    current_hw["gloss_raw"] = (str(current_hw["gloss_raw"]) + " " + line).strip()
            else:
                subentries.extend(parse_subentry_segments(line, current_hw, scan, book_page, tsv_1926_hpp, mx_hpp))

    # Write JSONL files
    def write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    write_jsonl(OUT_DIR / "headwords.jsonl", headwords)
    write_jsonl(OUT_DIR / "subentries.jsonl", subentries)
    write_jsonl(OUT_DIR / "ocr_issues.jsonl", ocr_issues)

    # Build hist_lex 256-bucket shards for OpenHakka-web preview
    print("Exporting 256 hist_lex preview shards to OpenHakka-web/public/data/hist_lex/...")
    hw_by_id = {str(h["id"]): h for h in headwords}
    subs_by_hw: dict[str, list[dict[str, object]]] = defaultdict(list)
    for s in subentries:
        subs_by_hw[str(s["headword_id"])].append(s)

    trusted_hw_ids = {
        str(h["id"])
        for h in headwords
        if h["rs_status"] in {"ok", "stroke_off_by_1", "recovered_unique"} and str(h["char"]) != "?" and str(h["gloss_raw"]).strip()
    }

    char_senses: dict[str, list[dict[str, object]]] = defaultdict(list)
    word_senses: dict[str, list[dict[str, object]]] = defaultdict(list)
    word_seen_rg: dict[str, set[tuple[str, str]]] = defaultdict(set)

    # 1. Single-char headword blocks
    for h in headwords:
        hid = str(h["id"])
        if hid not in trusted_hw_ids:
            continue
        ch = str(h["char"])
        gloss = str(h["gloss_raw"]).strip()
        rom = str(h["rom_raw"]).strip()
        hpp = rey_phrase_to_hpp(ch, rom, True, tsv_1926_hpp, mx_hpp)
        pg = h["book_page"]
        xr = list(h["cross_refs"])  # type: ignore[arg-type]
        my_subs = subs_by_hw.get(hid, [])
        col_ex = []
        for s in my_subs:
            if s["register"] == "colloquial" and str(s["gloss_raw"]).strip():
                sh = str(s["hak_expanded"])
                sr = str(s["rom_raw"])
                shpp = rey_phrase_to_hpp(sh, sr, False, tsv_1926_hpp, mx_hpp)
                sh_corr, chg = apply_char_syl_corrections(sh, shpp, char_rules)
                if chg:
                    sh = sh_corr
                    shpp = rey_phrase_to_hpp(sh, sr, False, tsv_1926_hpp, mx_hpp)
                ex_obj: dict[str, object] = {"h": sh, "r": sr, "g": str(s["gloss_raw"])}
                if shpp:
                    ex_obj["hpp"] = shpp
                col_ex.append(ex_obj)
                if len(col_ex) >= 6:
                    break
        lit_all = []
        for s in my_subs:
            if s["register"] == "literary" and str(s["gloss_raw"]).strip():
                sh = str(s["hak_expanded"])
                sr = str(s["rom_raw"])
                shpp = rey_phrase_to_hpp(sh, sr, False, tsv_1926_hpp, mx_hpp)
                sh_corr, chg = apply_char_syl_corrections(sh, shpp, char_rules)
                if chg:
                    sh = sh_corr
                    shpp = rey_phrase_to_hpp(sh, sr, False, tsv_1926_hpp, mx_hpp)
                lx_obj: dict[str, object] = {
                    "h": sh,
                    "r": sr,
                    "g": str(s["gloss_raw"]),
                    **({"c": list(s["citation_tags"])} if s["citation_tags"] else {}),
                }
                if shpp:
                    lx_obj["hpp"] = shpp
                lit_all.append(lx_obj)
        sense: dict[str, object] = {"r": rom, "g": gloss[:480], "l": "fr"}
        if hpp:
            sense["hpp"] = hpp
        if pg:
            sense["p"] = pg
        if xr:
            sense["xr"] = xr[:4]
        if col_ex:
            sense["ex"] = col_ex
        if lit_all:
            sense["litEx"] = lit_all[:4]
            sense["litCount"] = len(lit_all)
        char_senses[ch].append(sense)

    # 2. Multi-char colloquial compound blocks (keyed by verbatim hak_expanded + matched modern aliases)
    for s in subentries:
        hid = str(s["headword_id"])
        if hid not in trusted_hw_ids:
            continue
        if s["kind"] != "compound" or s["register"] != "colloquial":
            continue
        gloss = str(s["gloss_raw"]).strip()
        if not gloss:
            continue
        rom = str(s["rom_raw"]).strip()
        pg = s["book_page"]
        hak_exp = str(s["hak_expanded"])
        hpp_w = rey_phrase_to_hpp(hak_exp, rom, False, tsv_1926_hpp, mx_hpp)
        hak_corr, chg_w = apply_char_syl_corrections(hak_exp, hpp_w, char_rules)
        if chg_w:
            hak_exp = hak_corr
            hpp_w = rey_phrase_to_hpp(hak_exp, rom, False, tsv_1926_hpp, mx_hpp)
        target_keys = [hak_exp]
        for k in generate_modern_keys(hak_exp):
            ks = str(k)
            if ks != hak_exp and ks in oh_word_grade:
                target_keys.append(ks)
        for key in target_keys:
            if len(key) < 2:
                continue
            rg = (rom.lower(), gloss.lower())
            if rg in word_seen_rg[key]:
                continue
            word_seen_rg[key].add(rg)
            sense_w: dict[str, object] = {"r": rom, "g": gloss[:320], "l": "fr"}
            if hpp_w:
                sense_w["hpp"] = hpp_w
            if pg:
                sense_w["p"] = pg
            word_senses[key].append(sense_w)

    # Write self-describing single gzip-9 release bundle + ocr_issues.jsonl.gz
    all_titles = sorted(set(char_senses.keys()) | set(word_senses.keys()))
    entries_out: dict[str, list[dict[str, object]]] = {}
    for title in all_titles:
        senses = char_senses.get(title) if len(title) == 1 else word_senses.get(title)
        if not senses:
            continue
        entries_out[title] = senses[:6]

    # Apply targeted entry_patch corrections (Layer 3 verified fixes)
    applied_patches = 0
    if entry_patches:
        pending_moves: list[tuple[str, int, str, dict[str, object]]] = []
        drop_indices: dict[str, set[int]] = defaultdict(set)
        for (p_title, p_si, p_kind, p_idx), p_fields in entry_patches.items():
            slist = entries_out.get(p_title)
            if not slist or p_si >= len(slist):
                continue
            target_obj: dict[str, object] | None = None
            if p_kind == "sense":
                target_obj = slist[p_si]
            elif p_kind in {"ex", "litEx"}:
                sub_l = slist[p_si].get(p_kind)
                if isinstance(sub_l, list) and p_idx < len(sub_l):
                    target_obj = sub_l[p_idx]
            if target_obj is None:
                continue
            # Handle compound headword rename by re-keying the sense (never put "h" on sense!)
            if p_kind == "sense" and "h" in p_fields and len(p_title) >= 2:
                new_title = str(p_fields["h"]).strip()
                if "r" in p_fields:
                    target_obj["r"] = p_fields["r"]
                if "g" in p_fields:
                    target_obj["g"] = p_fields["g"]
                if new_title and new_title != p_title:
                    new_hpp = rey_phrase_to_hpp(new_title, str(target_obj.get("r", "")), False, tsv_1926_hpp, mx_hpp)
                    if new_hpp:
                        target_obj["hpp"] = new_hpp
                    pending_moves.append((p_title, p_si, new_title, dict(target_obj)))
                    drop_indices[p_title].add(p_si)
                    applied_patches += 1
                    continue
                if "r" in p_fields:
                    new_hpp = rey_phrase_to_hpp(p_title, str(target_obj.get("r", "")), False, tsv_1926_hpp, mx_hpp)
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
                is_hw_p = (p_kind == "sense" and len(p_title) == 1)
                h_for_hpp = p_title if p_kind == "sense" else str(target_obj.get("h", ""))
                r_for_hpp = str(target_obj.get("r", ""))
                new_hpp = rey_phrase_to_hpp(h_for_hpp, r_for_hpp, is_hw_p, tsv_1926_hpp, mx_hpp)
                if new_hpp:
                    target_obj["hpp"] = new_hpp
            applied_patches += 1

        # Remove renamed compound senses & insert under their corrected headword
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
        print(f"Applied {applied_patches} entry_patch corrections (renamed {len(pending_moves)} compound senses)")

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

    buckets: list[dict[str, object]] = [{} for _ in range(NUM_BUCKETS)]
    for title, trimmed in entries_out.items():
        buckets[fnv1a_bucket(title)][title] = {
            "title": title,
            "sources": [{"src": "rey1926", "senses": trimmed}],
        }

    bundle_bytes = json.dumps(
        {"source": "rey1926", "version": args.version, "entries": entries_out},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    bundle_gz = gzip.compress(bundle_bytes, compresslevel=9)
    (OUT_DIR / "rey1926.json.gz").write_bytes(bundle_gz)
    issues_bytes = (OUT_DIR / "ocr_issues.jsonl").read_bytes()
    (OUT_DIR / "ocr_issues.jsonl.gz").write_bytes(gzip.compress(issues_bytes, compresslevel=9))

    raw_sizes: list[int] = []
    gz_sizes: list[int] = []
    if HIST_LEX_DIR is not None:
        if HIST_LEX_DIR.exists():
            shutil.rmtree(HIST_LEX_DIR)
        HIST_LEX_DIR.mkdir(parents=True, exist_ok=True)
        for bidx in range(NUM_BUCKETS):
            payload = json.dumps(buckets[bidx], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            (HIST_LEX_DIR / f"x{bidx:03d}.json").write_bytes(payload)
            raw_sizes.append(len(payload))
            gz_sizes.append(len(gzip.compress(payload, compresslevel=6)))
    else:
        for bidx in range(NUM_BUCKETS):
            payload = json.dumps(buckets[bidx], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            raw_sizes.append(len(payload))
            gz_sizes.append(len(gzip.compress(payload, compresslevel=6)))

    # Diagnostic summary
    rs_counts = Counter(str(h["rs_status"]) for h in headwords)
    kind_counts = Counter(str(s["kind"]) for s in subentries)
    reg_counts = Counter(str(s["register"]) for s in subentries)
    top_repairs = [
        it for it in ocr_issues
        if it["issue"] in {"radical_mismatch", "missing_char"}
        and it["candidates"]
        and it["candidates"][0]["onset_match"]  # type: ignore[index]
    ]
    exact_on_co = [
        it for it in top_repairs
        if it["candidates"][0]["coda_match"]  # type: ignore[index]
    ]

    hw_chars = {str(h["char"]) for h in headwords if str(h["char"]) != "?"}
    hw_in_core = hw_chars & set(core_chars.keys())
    hw_core_no_zh = {c for c in hw_in_core if not core_chars[c].get("zh")}
    hit_mod_by_grade: Counter[str] = Counter()
    rev_hits = set()
    for w in word_senses:
        if w in oh_word_grade:
            hit_mod_by_grade[oh_word_grade[w]] += 1
            if w in review_words:
                rev_hits.add(w)

    # Evaluate Rey -> H++ conversion accuracy on single-reading ok headwords vs 1926綜合.tsv
    eval_n = 0
    rule_base_ok = 0
    rule_full_ok = 0
    hyb_full_ok = 0
    rule_miss_examples: list[tuple[str, str, str, str]] = []
    for h in headwords:
        if h["rs_status"] != "ok":
            continue
        ch = str(h["char"])
        cands = tsv_1926_hpp.get(ch, [])
        if len(cands) != 1:
            continue
        rom_first = str(h["rom_raw"]).split(",")[0].strip().split()
        if not rom_first:
            continue
        rb, rt = rey_syl_to_hpp_rule(rom_first[0])
        if not rb:
            continue
        tb, tt = _split_hpp_bt(cands[0])
        hyb = snap_hpp_with_lexicon(ch, rb, rt, tsv_1926_hpp, mx_hpp, is_headword=True)
        eval_n += 1
        if rb == tb:
            rule_base_ok += 1
        elif len(rule_miss_examples) < 15:
            rule_miss_examples.append((ch, rom_first[0], f"{rb}{rt}", cands[0]))
        if f"{rb}{rt}" == cands[0]:
            rule_full_ok += 1
        if hyb == cands[0]:
            hyb_full_ok += 1

    report = [
        "# Rey (1926)《客法大辭典》v3 解析與 `hist_lex` 分片報告",
        "",
        f"- 預處理修復：LaTeX 上標合行 **{joined_latex:,}** · 折行異體字頭合行 **{joined_wrapped_hw:,}** · 獨立出處標記併入 **{attached_cites:,}** · 連續重複行去重 **{dedup_skipped:,}**",
        f"- 字頭：`{len(headwords):,}` 條（去重有效漢字 `{len(hw_chars):,}`；信任入庫 `ok/stroke±1/recovered_unique`：`{len(trusted_hw_ids):,}`）",
        f"- 子條目：`{len(subentries):,}`（`compound` {kind_counts['compound']:,} · `sentence` {kind_counts['sentence']:,} · `note` {kind_counts['note']:,}；口語 {reg_counts['colloquial']:,} / 文言 {reg_counts['literary']:,}）",
        f"- Unihan 校驗：`ok` **{rs_counts['ok']:,}** ({rs_counts['ok']*100/max(1,len(headwords)):.1f}%) · `stroke±1` **{rs_counts['stroke_off_by_1']:,}** · `recovered_unique` **{rs_counts['recovered_unique']:,}** · `radical_mismatch` **{rs_counts['radical_mismatch']:,}** · `missing_char` **{rs_counts['missing_char']:,}**",
        f"- 聲母+韻尾聯合命中候選正字：聲母吻合 **{len(top_repairs):,}** · 聲韻皆吻合 **{len(exact_on_co):,}** / {rs_counts['radical_mismatch'] + rs_counts['missing_char']:,}",
        f"- Rey → H++ 轉換校驗（單讀音 `ok` 字頭 vs `1926綜合.tsv`，n={eval_n:,}）：純規則聲韻準確率 **{rule_base_ok*100/max(1,eval_n):.1f}%** · 純規則含聲調 **{rule_full_ok*100/max(1,eval_n):.1f}%** · 雙層詞典校準含聲調 **{hyb_full_ok*100/max(1,eval_n):.1f}%**",
        "",
        "## `hist_lex` 懶加載分片（已輸出至 `OpenHakka-web/public/data/hist_lex/`）",
        f"- 總收錄詞條頭：`{len(all_titles):,}`（單字 `{len(char_senses):,}` · 多字口語複詞 `{len(word_senses):,}`）",
        f"- 分片體積：平均 raw `{sum(raw_sizes)/NUM_BUCKETS/1024:.1f} KiB`（max `{max(raw_sizes)/1024:.1f} KiB`），平均 gz **`{sum(gz_sizes)/NUM_BUCKETS/1024:.1f} KiB`**（max `{max(gz_sizes)/1024:.1f} KiB`）",
        f"- OpenHakka 單字覆蓋：`{len(hw_in_core):,}`（其中缺中文釋義 `{len(hw_core_no_zh):,}`）",
        f"- OpenHakka 105k 詞表命中（僅信任字頭口語複詞）：`{sum(hit_mod_by_grade.values()):,}`（`{dict(hit_mod_by_grade)}`），命中 `review_queue` 高頻空白詞 **`{len(rev_hits):,}`**",
    ]
    (OUT_DIR / "diagnostic_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))

    rec_hws = [h for h in headwords if h["rs_status"] == "recovered_unique"]
    print(f"\n=== Recovered unique missing_char examples ({len(rec_hws)} total) ===")
    for h in rec_hws[:20]:
        print(f"  {h['char']} ({h['radical']},{h['strokes']}) {h['rom_raw']} p.{h['book_page']}: {str(h['gloss_raw'])[:60]}")

    print("\n=== Pure rule segmental mismatch samples ===")
    for ex in rule_miss_examples:
        print(" ", ex)

    print("\n=== Spot checks in hist_lex shards ===")
    for k in ["發", "夢", "發夢", "發虱嫣", "懷", "頭", "一張凳", "倒轉頭", "打把勢", "食裡飯唔曾"]:
        b = fnv1a_bucket(k)
        val = buckets[b].get(k)
        print(f"[{k}] (x{b:03d}):", json.dumps(val, ensure_ascii=False)[:480] if val else "MISSING")

if __name__ == "__main__":
    main()
