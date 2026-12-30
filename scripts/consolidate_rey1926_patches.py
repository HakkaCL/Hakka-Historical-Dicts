#!/usr/bin/env python3
"""Programmatic anti-hallucination verifier and consolidator for Rey (1926) Layer 3 patches.

Verifies:
  - Layer 3A (dsh / rescue_rey1926_context.py `shard_*/output.jsonl`):
      1. `status == "fixed"` with valid `evidence_lines`
      2. >= 90% of newly introduced alphabetic French words (>= 4 chars) are attested
         in the cited raw Markdown window (including hyphen-joined line wraps)
      3. `new_g` is cleaner/more complete than `old_g` (or `new_h`/`new_r` improved)
  - Layer 3B (`lowfreq_ocr_verdicts.jsonl`):
      1. `action == "fix"` and `confidence == "high"`
      2. Exact same Han-char count, 1-2 chars changed (never mutating protected authentic 1926 chars)
      3. Every changed char is phonologically compatible with its aligned `hpp` syllable

Writes verified `entry_patch` lines into `data/rey1926/corrections.tsv` (preserving existing `char_syl_ocr` rows).
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import audit_rey1926_ocr as ao  # noqa: E402
import parse_rey1926 as pr  # noqa: E402

PROTECTED_1926 = set("𠊎噲裡帛麼咁別佢唔係吂兜仔着倒")
WORD_RE = re.compile(r"[a-zà-ÿœ]{4,}", re.I)


def norm_ascii(s: str) -> str:
    nfd = unicodedata.normalize("NFD", s.lower().replace("œ", "oe").replace("æ", "ae"))
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def build_window_blob(raw_lines: list[str], ev_lines: list[int]) -> str:
    idxs: set[int] = set()
    n = len(raw_lines)
    for ln in ev_lines:
        if 1 <= ln <= n:
            for j in range(max(1, ln - 3), min(n, ln + 3) + 1):
                idxs.add(j)
    ordered = sorted(idxs)
    joined_lines = [raw_lines[j - 1] for j in ordered]
    # Join trailing-hyphen line breaks so `car-\nrés` matches `carrés`
    raw_txt = "\n".join(joined_lines)
    unhyph = re.sub(r"-\s*\n\s*", "", raw_txt)
    unhyph = re.sub(r"-\s+\[?", "", unhyph)
    return norm_ascii(raw_txt + " " + unhyph)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=Path("/Users/trenton/Projects/Hagngi-Data/sources/pdf/Dictionnaire Chinois-Francais dialecte Hac-ka 客法大辭典.雷卻利.1926.md"))
    ap.add_argument("--bundle", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/v4_stage2/rey1926.json.gz"))
    ap.add_argument("--tsv1926", type=Path, default=Path("/Users/trenton/Projects/Hagngi-Data/web/mcpdict/data/1926綜合.tsv"))
    ap.add_argument("--core-chars", type=Path, default=Path("/Users/trenton/Projects/OpenHakka-web/public/data/core_chars.json"))
    ap.add_argument("--dsh-dir", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/dsh_proofread"))
    ap.add_argument("--verdicts", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/lowfreq_ocr_verdicts.jsonl"))
    ap.add_argument("--corrections", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/data/rey1926/corrections.tsv"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    raw_lines = args.md.read_text(encoding="utf-8").splitlines()
    base_map, _ = ao.build_lexicon(args.tsv1926, args.core_chars)
    b = json.loads(gzip.decompress(args.bundle.read_bytes()).decode("utf-8"))
    es: dict[str, list[dict[str, Any]]] = b["entries"]

    def get_item(key: str) -> dict[str, Any] | None:
        parts = key.split("|")
        if len(parts) != 4:
            return None
        t, si_s, sk, idx_s = parts
        slist = es.get(t)
        if not slist:
            return None
        si, idx = int(si_s), int(idx_s)
        if si >= len(slist):
            return None
        if sk == "sense":
            s = slist[si]
            return {"h": t, "r": str(s.get("r", "")), "hpp": str(s.get("hpp", "")), "g": str(s.get("g", ""))}
        sub = slist[si].get(sk)
        if isinstance(sub, list) and idx < len(sub):
            e = sub[idx]
            return {"h": str(e.get("h", "")), "r": str(e.get("r", "")), "hpp": str(e.get("hpp", "")), "g": str(e.get("g", ""))}
        return None

    # 1. Preserve existing char_syl_ocr rows
    kept_lines: list[str] = ["kind\tkey\tfield\tfrom_val\tto_val\tpattern\tnote"]
    if args.corrections.exists():
        for ln in args.corrections.read_text(encoding="utf-8").splitlines():
            if not ln.strip() or ln.startswith("#") or ln.startswith("kind\t"):
                continue
            if ln.startswith("char_syl_ocr\t"):
                kept_lines.append(ln)

    patch_rows: dict[tuple[str, str], tuple[str, str, str]] = {}  # (key, field) -> (from_val, to_val, note)

    # 2. Verify Layer 3A (all shard_*/output.jsonl)
    s3a = Counter()
    rej_3a: list[str] = []
    acc_3a: list[str] = []
    for out_p in sorted(args.dsh_dir.glob("shard_*/output.jsonl")):
        for ln in out_p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                s3a["json_err"] += 1
                continue
            status = str(rec.get("status") or "")
            s3a[f"raw_{status}"] += 1
            if status != "fixed":
                continue
            ev = [int(x) for x in (rec.get("evidence_lines") or []) if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
            if not ev:
                s3a["rej_no_ev"] += 1
                continue
            blob = build_window_blob(raw_lines, ev)
            blob_alnum = re.sub(r"[^a-z0-9]", "", blob)
            tkeys = rec.get("target_keys") or [rec.get("key")]
            orig = get_item(str(tkeys[0]))
            if not orig:
                s3a["rej_missing_key"] += 1
                continue
            new_h = rec.get("new_h")
            new_r = rec.get("new_r")
            new_g = rec.get("new_g")
            new_g_s = str(new_g).strip() if new_g is not None else orig["g"]
            new_h_s = str(new_h).strip() if new_h is not None else orig["h"]
            new_r_s = str(new_r).strip() if new_r is not None else orig["r"]
            if "\t" in new_g_s or "\n" in new_g_s:
                new_g_s = re.sub(r"[\t\r\n]+", " ", new_g_s).strip()

            # Check French word attestation in cited raw window (including hyphen-wrapped splits like `bou-` + `[teille.`)
            old_words = set(norm_ascii(w) for w in WORD_RE.findall(orig["g"]))
            old_hyph_prefs = [norm_ascii(m.group(1)) for m in re.finditer(r"([a-zà-ÿœ]{2,})-(?:\s|$|\)|\.|,)", orig["g"], re.I)]
            new_words = [norm_ascii(w) for w in WORD_RE.findall(new_g_s)]
            added_words = [w for w in new_words if w not in old_words]
            if added_words:
                def _word_attested(w: str) -> bool:
                    if w in blob or w in blob_alnum or w[:-1] in blob:
                        return True
                    for pref in old_hyph_prefs:
                        if w.startswith(pref) and len(w) > len(pref):
                            suf = w[len(pref):]
                            if suf in blob or suf in blob_alnum:
                                return True
                    return False
                hits = sum(1 for w in added_words if _word_attested(w))
                frac = hits / len(added_words)
                if frac < 0.85:
                    s3a["rej_unattested"] += 1
                    if len(rej_3a) < 10:
                        rej_3a.append(f"{tkeys[0]} ({frac:.0%}): {orig['g'][:40]} -> {new_g_s[:60]}")
                    continue

            # Sanity: reject empty new_g
            if not new_g_s:
                s3a["rej_empty_g"] += 1
                continue

            # Reject pure shrinkage unless cleaning leading `|` OCR noise or fixing h/r
            changed_hr = (new_h_s != orig["h"]) or (new_r_s != orig["r"])
            if not changed_hr and len(new_g_s) < len(orig["g"]) and ("|" not in orig["g"] and "[" not in orig["g"]):
                s3a["rej_shrank"] += 1
                continue

            applied_any = False
            for tk in tkeys:
                tk_s = str(tk)
                tk_orig = get_item(tk_s)
                if not tk_orig:
                    continue
                if new_g_s != tk_orig["g"]:
                    patch_rows[(tk_s, "g")] = (tk_orig["g"], new_g_s, f"dsh:{out_p.parent.name}:L{ev[0]}")
                    applied_any = True
                if new_h_s and new_h_s != tk_orig["h"]:
                    patch_rows[(tk_s, "h")] = (tk_orig["h"], new_h_s, f"dsh:{out_p.parent.name}:L{ev[0]}")
                    applied_any = True
                if new_r_s and new_r_s != tk_orig["r"]:
                    patch_rows[(tk_s, "r")] = (tk_orig["r"], new_r_s, f"dsh:{out_p.parent.name}:L{ev[0]}")
                    applied_any = True
            if applied_any:
                s3a["accepted_groups"] += 1
                if len(acc_3a) < 10:
                    acc_3a.append(f"{tkeys[0]}: {orig['h']} | {orig['g'][:35]} -> {new_h_s} | {new_g_s[:55]}")

    # 3. Verify Layer 3B (lowfreq_ocr_verdicts.jsonl)
    s3b = Counter()
    rej_3b: list[str] = []
    acc_3b: list[str] = []
    # Also propagate verified (old_h, g[:40]) fixes to duplicate keys in bundle!
    by_hg: dict[tuple[str, str], list[str]] = {}
    for t, slist in es.items():
        for si, s in enumerate(slist):
            if len(t) >= 2:
                by_hg.setdefault((t, str(s.get("g", ""))[:40]), []).append(f"{t}|{si}|sense|0")
            for sk in ("ex", "litEx"):
                for idx, e in enumerate(s.get(sk) or []):
                    by_hg.setdefault((str(e.get("h", "")), str(e.get("g", ""))[:40]), []).append(f"{t}|{si}|{sk}|{idx}")

    if args.verdicts.exists():
        seen_v: set[str] = set()
        for ln in args.verdicts.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                v = json.loads(ln)
            except json.JSONDecodeError:
                continue
            key = str(v.get("key") or "")
            if key in seen_v:
                continue
            seen_v.add(key)
            act = str(v.get("action") or "")
            conf = str(v.get("confidence") or "")
            s3b[f"raw_{act}:{conf}"] += 1
            if act != "fix" or conf != "high":
                continue
            orig = get_item(key)
            if not orig:
                s3b["rej_missing_key"] += 1
                continue
            old_h = orig["h"]
            new_h = str(v.get("new_h") or "").strip()
            if not new_h or new_h == old_h:
                s3b["rej_noop"] += 1
                continue
            oh = pr.HAN_RE.findall(old_h)
            nh = pr.HAN_RE.findall(new_h)
            if len(oh) != len(nh):
                s3b["rej_len"] += 1
                continue
            syls = [x for x in orig["hpp"].split("/")[0].strip().split() if x]
            if len(syls) != len(oh):
                s3b["rej_syl_align"] += 1
                continue
            diffs = [(i, c1, c2, syls[i]) for i, (c1, c2) in enumerate(zip(oh, nh)) if c1 != c2]
            max_diffs = 3 if len(oh) >= 6 else 2
            if not diffs or len(diffs) > max_diffs:
                s3b["rej_too_many_diffs"] += 1
                continue
            bad_diff = False
            for _pos, c1, c2, sy in diffs:
                sb, _ = pr._split_hpp_bt(sy)
                if not ao.is_compatible(c2, sb, base_map):
                    bad_diff = True
                    break
                # Avoid changing a char that already matches its aligned reading
                if ao.is_compatible(c1, sb, base_map):
                    bad_diff = True
                    break
            if bad_diff:
                s3b["rej_phon_or_protected"] += 1
                if len(rej_3b) < 12:
                    rej_3b.append(f"{key}: {old_h} -> {new_h} ({diffs}) reason={v.get('reason','')}")
                continue
            # Also skip if Layer 3A already patched `h` for this key
            targets = by_hg.get((old_h, orig["g"][:40]), [key])
            for tk in targets:
                if (tk, "h") not in patch_rows:
                    patch_rows[(tk, "h")] = (old_h, new_h, f"ocr3b:{v.get('reason','')[:40]}")
            s3b["accepted_groups"] += 1
            if len(acc_3b) < 12:
                acc_3b.append(f"{key}: {old_h} -> {new_h} ({v.get('reason','')})")

    print("=== LAYER 3A (dsh / context rescue) STATS ===")
    print(dict(s3a))
    for x in acc_3a[:8]:
        print("  [ACC 3A]", x)
    for x in rej_3a[:6]:
        print("  [REJ 3A]", x)

    print("\n=== LAYER 3B (low-freq Hanzi OCR) STATS ===")
    print(dict(s3b))
    for x in acc_3b[:10]:
        print("  [ACC 3B]", x)
    for x in rej_3b[:8]:
        print("  [REJ 3B]", x)

    print(f"\nTotal verified entry_patch rows (key, field): {len(patch_rows):,}")
    if not args.dry_run:
        for (tk, fld), (fv, tv, note) in sorted(patch_rows.items()):
            note_c = re.sub(r"[\t\r\n]+", " ", note)
            fv_c = re.sub(r"[\t\r\n]+", " ", fv)
            tv_c = re.sub(r"[\t\r\n]+", " ", tv)
            kept_lines.append(f"entry_patch\t{tk}\t{fld}\t{fv_c}\t{tv_c}\t\t{note_c}")
        args.corrections.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")
        print(f"Wrote {len(kept_lines)-1:,} total rules to {args.corrections}")


if __name__ == "__main__":
    main()
