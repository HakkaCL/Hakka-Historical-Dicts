#!/usr/bin/env python3
"""Layer 2 phonology-vs-Hanzi OCR audit and Layer 3 queue exporter for Rey (1926)."""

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
import parse_rey1926 as pr  # noqa: E402

# Authentic 1926 Rey vernacular orthographies that shouldn't be flagged as OCR typos
AUTH_WHITELIST: dict[str, set[str]] = {
    "個": {"ge", "ke", "go"},
    "个": {"ge", "ke", "go"},
    "裡": {"le", "li", "e"},
    "哩": {"le", "li", "e"},
    "里": {"le", "li"},
    "帛": {"ped", "ted", "hed", "ded", "bed", "med"},
    "我": {"ngai", "nga", "ngo", "ngai2"},
    "麼": {"mo", "mu", "mud", "ma"},
    "麽": {"mo", "mu", "mud", "ma"},
    "咁": {"an", "am", "gam"},
    "別": {"bun", "pun", "bied", "ped"},
    "分": {"bun", "fun", "bin"},
    "佢": {"gi", "gia", "ki", "kia"},
    "子": {"zii", "ze", "zi", "e"},
    "仔": {"zii", "ze", "zi", "zai"},
    "唔": {"m", "ng", "mu", "mo", "mg"},
    "係": {"he", "hi"},
    "着": {"chog", "zhog", "chag", "zhag"},
    "著": {"chog", "zhog", "zhu"},
    "頭": {"teu", "to", "tu"},
    "拿": {"na", "la"},
    "吂": {"mang", "m"},
    "噲": {"voi", "oi", "kui"},
    "冇": {"mo", "mau"},
    "𠊎": {"ngai", "nga"},
    "𠚼": {"bun", "bin"},
    "佬": {"lau", "lo"},
    "兜": {"deu", "teu"},
    "倒": {"dau", "do"},
    "到": {"dau", "do"},
    "得": {"ded", "ted"},
    "過": {"guo", "go"},
    "去": {"hi", "ki"},
    "來": {"loi", "lai", "le"},
    "哪": {"na", "la", "a"},
    "呢": {"ni", "li", "ne"},
    "阿": {"a", "o"},
    "啊": {"a", "o"},
    "呀": {"a", "ia"},
    "佢": {"gi", "gia", "ki"},
    "這": {"lia", "ia", "zhe"},
    "裡": {"le", "li", "lia", "ia"},
    "那": {"nai", "na", "man", "lai"},
    "許": {"he", "e", "hi", "hiu"},
    "都": {"du", "tu", "do"},
    "只": {"zhid", "zid", "zha"},
    "隻": {"zhag", "zhad", "chag"},
    "好": {"hau", "ho"},
    "愛": {"oi", "ai"},
    "話": {"va", "fa"},
    "人": {"ngin", "nin", "in"},
    "日": {"ngid", "nid", "id"},
    "二": {"ngi", "ni", "e"},
    "兒": {"ngi", "i", "e"},
    "還": {"han", "van", "fan"},
    "嗎": {"mo", "ma"},
    "吃": {"shid", "kid"},
    "食": {"shid", "sii"},
    "轉": {"zhon", "zhong"},
    "說": {"shod", "sod"},
    "多": {"do", "to"},
    "打": {"da", "ta"},
    # Legitimate Rey 1926 romanization spellings (not OCR errors)
    "兩": {"leong", "liong"},
    "量": {"leong", "liong"},
    "良": {"leong", "liong"},
    "糧": {"leong", "liong"},
    "凉": {"leong", "liong"},
    "梁": {"leong", "liong"},
    "輛": {"leong", "liong"},
    "亮": {"leong", "liong"},
    "領": {"leang", "liang"},
    "嶺": {"leang", "liang"},
    "食": {"shid", "shud", "sii"},
    "裡": {"le", "li", "e"},
    "心": {"sim", "sum"},
    "得": {"ded", "de"},
    "一": {"id", "i"},
    "試": {"shii", "chii"},
    "柴": {"cai", "ciau"},
    "值": {"ced", "chid"},
    "程": {"chin", "chang"},
}


def build_lexicon(tsv1926_path: Path, core_chars_path: Path) -> tuple[dict[str, set[str]], dict[str, list[str]]]:
    base_map: dict[str, set[str]] = defaultdict(set)
    base_to_chars: dict[str, list[str]] = defaultdict(list)

    def add_entry(ch: str, base: str) -> None:
        if not ch or not base:
            return
        if base not in base_map[ch]:
            base_map[ch].add(base)
            base_to_chars[base].append(ch)

    for ch, bases in AUTH_WHITELIST.items():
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
        for raw in rec.get("r", {}).get("meixian", []):
            raw_clean = re.sub(r"\*.*$", "", raw)
            b, _ = pr._split_hpp_bt(raw_clean)
            add_entry(ch, b)
        # Also allow Huiyang/HongKong only for very broad stopgap? No — keep tight to Jiaying/Meixian!

    return base_map, base_to_chars


def is_compatible(ch: str, hpp_base: str, base_map: dict[str, set[str]]) -> bool:
    known = base_map.get(ch)
    if not known:
        # Unknown rare char: skip aggressive mismatch flagging
        return True
    if hpp_base in known:
        return True
    r_on, r_rm = pr._hpp_onset_rime(hpp_base)
    r_co = pr._hpp_coda_key(hpp_base)
    for kb in known:
        if pr._is_close_ocr_base(hpp_base, kb, is_headword=False):
            return True
        k_on, k_rm = pr._hpp_onset_rime(kb)
        if r_on == k_on and pr._hpp_coda_key(kb) == r_co and (r_rm[:1] == k_rm[:1]):
            return True
        # Allow zh/ch/sh <-> z/c/s with same first vowel and coda
        if pr.PAL_PAIR.get(r_on) == k_on and pr._hpp_coda_key(kb) == r_co and (r_rm[:1] == k_rm[:1]):
            return True
        # Allow ng- <-> n- <-> zero- before i (common Rey OCR confusion)
        if {r_on, k_on} <= {"ng", "n", ""} and pr._hpp_coda_key(kb) == r_co and (r_rm[:1] == k_rm[:1]):
            return True
        # Allow u/o confusion in OCR (móung/móing/pōt/boân)
        if r_on == k_on and pr._hpp_coda_key(kb) == r_co and {r_rm[:1], k_rm[:1]} <= {"u", "o"}:
            return True
        # Allow f-/v-/h- in Hakka / Rey OCR
        if {r_on, k_on} <= {"f", "v", "h"} and r_rm == k_rm:
            return True
        # Allow p/b, t/d, k/g aspiration OCR drop
        if pr.ASP_PAIR.get(r_on) == k_on and pr._hpp_coda_key(kb) == r_co and (r_rm[:1] == k_rm[:1]):
            return True
    return False


def is_truncated_gloss(g: str) -> bool:
    s = g.strip()
    if not s:
        return True
    if len(s) <= 4:
        return True
    if s.endswith("-") or s.endswith("(V.") or s.endswith("(Voir") or s.endswith("(pour") or s.endswith("(v."):
        return True
    if s.count("(") > s.count(")"):
        return True
    if s.startswith("[") or "] " in s[:15]:
        return True
    if "|" in s:
        return True
    return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--headwords", type=Path, required=True)
    ap.add_argument("--subentries", type=Path, required=True)
    ap.add_argument("--tsv1926", type=Path, required=True)
    ap.add_argument("--core-chars", type=Path, required=True)
    ap.add_argument("--v020-bundle", type=Path, default=None)
    ap.add_argument("--export-queues", action="store_true")
    ap.add_argument("--dsh-queue", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/dsh_proofread/dmg_rescue_queue.jsonl"))
    ap.add_argument("--lowfreq-queue", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/audit_lowfreq_ocr.jsonl"))
    ap.add_argument("--top-k", type=int, default=65)
    ap.add_argument("--skip-chars-file", type=Path, default=None)
    args = ap.parse_args()

    base_map, base_to_chars = build_lexicon(args.tsv1926, args.core_chars)
    b = json.loads(gzip.decompress(args.bundle.read_bytes()).decode("utf-8"))
    es: dict[str, list[dict[str, Any]]] = b["entries"]

    # Build lookup to source markdown line numbers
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
        k = (str(obj["hak_expanded"]), str(obj["gloss_raw"])[:40])
        lno = int(obj["line"]) if "line" in obj else hw_id_line.get(str(obj.get("headword_id", "")), 0)
        if lno:
            sub_line.setdefault(k, (lno, obj.get("book_page"), int(obj["scan"])))

    v020_dmg_keys: set[tuple[str, int, str, int]] = set()
    if args.v020_bundle and args.v020_bundle.exists():
        vb = json.loads(gzip.decompress(args.v020_bundle.read_bytes()).decode("utf-8"))
        for t, slist in vb["entries"].items():
            for si, s in enumerate(slist):
                if s.get("dmg"):
                    v020_dmg_keys.add((t, si, "sense", 0))
                for ei, e in enumerate(s.get("ex") or []):
                    if e.get("dmg"):
                        v020_dmg_keys.add((t, si, "ex", ei))
                for li, e in enumerate(s.get("litEx") or []):
                    if e.get("dmg"):
                        v020_dmg_keys.add((t, si, "litEx", li))

    pair_counts: Counter[tuple[str, str]] = Counter()
    pair_samples: dict[tuple[str, str], list[str]] = defaultdict(list)
    item_mismatches: list[dict[str, Any]] = []
    dmg_queue: list[dict[str, Any]] = []
    seen_dmg_keys: set[tuple[str, int, str, int]] = set()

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
            # Check compound sense
            items: list[tuple[str, int, str, str, str, str]] = []
            if len(title) >= 2:
                items.append(("sense", 0, title, str(s.get("r", "")), str(s.get("hpp", "")), str(s.get("g", ""))))
            else:
                if (title, si, "sense", 0) in v020_dmg_keys or is_truncated_gloss(str(s.get("g", ""))):
                    maybe_add_dmg(title, si, "sense", 0, title, str(s.get("r", "")), str(s.get("hpp", "")), str(s.get("g", "")), pg, "v020_dmg_or_trunc")
            for ei, e in enumerate(s.get("ex") or []):
                items.append(("ex", ei, str(e.get("h", "")), str(e.get("r", "")), str(e.get("hpp", "")), str(e.get("g", ""))))
            for li, e in enumerate(s.get("litEx") or []):
                items.append(("litEx", li, str(e.get("h", "")), str(e.get("r", "")), str(e.get("hpp", "")), str(e.get("g", ""))))

            for skind, idx, h, r, hpp, g in items:
                han_chars = pr.HAN_RE.findall(h)
                syls = [x for x in hpp.split("/")[0].strip().split() if x] if hpp else []
                reasons: list[str] = []
                if (title, si, skind, idx) in v020_dmg_keys:
                    reasons.append("v020_dmg")
                if is_truncated_gloss(g):
                    reasons.append("trunc_g")
                if len(han_chars) >= 2 and len(han_chars) != len(syls):
                    reasons.append("syl_mm")
                if reasons:
                    # Prioritize true dmg / trunc_g / severe syl_mm for dsh
                    maybe_add_dmg(title, si, skind, idx, h, r, hpp, g, pg, ",".join(reasons))

                if len(han_chars) == len(syls) and len(han_chars) >= 2:
                    suspects: list[dict[str, Any]] = []
                    for pos, (ch, sy) in enumerate(zip(han_chars, syls)):
                        sb, _ = pr._split_hpp_bt(sy)
                        if not is_compatible(ch, sb, base_map):
                            pair_counts[(ch, sb)] += 1
                            if len(pair_samples[(ch, sb)]) < 3:
                                pair_samples[(ch, sb)].append(f"{h} ({sy}) {g[:35]}")
                            suspects.append({
                                "pos": pos,
                                "char": ch,
                                "hpp": sy,
                                "known": sorted(base_map.get(ch, set()))[:5],
                                "cands": base_to_chars.get(sb, [])[:12],
                            })
                    if suspects:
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
                            "suspects": suspects,
                        })

    print(f"Total aligned item mismatches: {len(item_mismatches):,}")
    print(f"Unique (char, hpp_base) mismatch pairs: {len(pair_counts):,}")
    print(f"Total dmg/trunc/mismatch rescue queue: {len(dmg_queue):,}")
    print(f"\n=== TOP {args.top_k} (wrong_char, hpp_base) CLUSTERS ===")
    for (ch, sb), cnt in pair_counts.most_common(args.top_k):
        cands = "".join(base_to_chars.get(sb, [])[:10])
        samp = " ; ".join(pair_samples[(ch, sb)][:2])
        print(f"  {cnt:4d}  {ch} / {sb:6s}  known={sorted(base_map.get(ch,set()))[:3]}  cands={cands}  ex={samp}")

    if args.export_queues:
        args.dsh_queue.parent.mkdir(parents=True, exist_ok=True)
        # Prioritize v020_dmg and trunc_g first; keep items with line_no (or all v020_dmg)
        dmg_prio = [x for x in dmg_queue if ("v020_dmg" in x["reason"] or "trunc_g" in x["reason"]) and x["line"] is not None]
        with args.dsh_queue.open("w", encoding="utf-8") as fout:
            for row in dmg_prio:
                fout.write(json.dumps(row, ensure_ascii=False) + "\n")

        # Low-freq OCR queue: keep items where mismatch pair occurs <= 20 times (or not handled by corrections.tsv)
        skip_pairs: set[tuple[str, str]] = set()
        if args.skip_chars_file and args.skip_chars_file.exists():
            for ln in args.skip_chars_file.read_text(encoding="utf-8").splitlines():
                if not ln.strip() or ln.startswith("#") or ln.startswith("kind\t"):
                    continue
                ps = ln.split("\t")
                if ps[0] == "char_syl_ocr":
                    skip_pairs.add((ps[1], ps[5]))
        # Keep unique `(h, g)` deduplicated low-freq mismatches
        seen_hg: set[tuple[str, str]] = set()
        low_rows: list[dict[str, Any]] = []
        for row in item_mismatches:
            hg = (row["h"], row["g"][:40])
            if hg in seen_hg:
                continue
            seen_hg.add(hg)
            low_rows.append(row)
        args.lowfreq_queue.parent.mkdir(parents=True, exist_ok=True)
        with args.lowfreq_queue.open("w", encoding="utf-8") as fout:
            for row in low_rows:
                fout.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"\nExported dsh queue (v020_dmg/trunc_g with line_no): {len(dmg_prio):,} -> {args.dsh_queue}")
        print(f"Exported low-freq OCR queue (deduped): {len(low_rows):,} -> {args.lowfreq_queue}")


if __name__ == "__main__":
    main()
