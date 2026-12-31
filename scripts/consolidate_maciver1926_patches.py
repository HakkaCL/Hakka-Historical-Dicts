#!/usr/bin/env python3
"""Programmatic anti-hallucination verifier and two-stage consolidator for MacIver (1926) Layer 3 patches.

Modes:
  --write-hw-only:
      Preserves existing `char_syl_ocr` rows and writes:
        - 7 official MacIver ERRATA leading-char `hw_char_patch` rows
        - programmatically validated `hw_char_patch` rows from `maciver_hw_verdicts.jsonl`
      After running this mode, rebuild `_work/maciver_stage2b/` with `parse_maciver1926.py`.

  (default full consolidate):
      Preserves `char_syl_ocr` + `hw_char_patch` rows, verifies Layer 3A (`maciver_dsh/shard_*/output.jsonl`)
      and Layer 3B (`maciver_lowfreq_verdicts.jsonl`), resolves keys against `--bundle` (`stage2b`)
      with fallback lookup via `(orig_h, orig_g[:40])` from `--stage2-bundle` (`stage2`), and writes
      verified `entry_patch` rows into `data/maciver1926/corrections.tsv`.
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
import audit_maciver1926_ocr as am  # noqa: E402
import parse_maciver1926 as pm  # noqa: E402
import parse_rey1926 as pr  # noqa: E402

WORD_RE = re.compile(r"[a-z]{4,}", re.I)

# Official MacIver 1926 ERRATA leading-character corrections (verified line numbers in OCR Markdown)
OFFICIAL_ERRATA_HW: list[tuple[int, str, str, str]] = [
    (290, "𩚚", "𩛟", "errata:4a"),
    (396, "鴨", "狎", "errata:6a"),
    (402, "狎", "鴨", "errata:6a"),
    (11232, "御", "銜", "errata:164a"),
    (11239, "啣", "銜", "errata:164b"),
    (16772, "禊", "褉", "errata:256a"),
    (23438, "崔", "雀", "errata:358b"),
]


def norm_ascii(s: str) -> str:
    nfd = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def build_window_blob(raw_lines: list[str], ev_lines: list[int]) -> str:
    idxs: set[int] = set()
    n = len(raw_lines)
    for ln in ev_lines:
        if 1 <= ln <= n:
            for j in range(max(1, ln - 3), min(n, ln + 3) + 1):
                idxs.add(j)
    joined_lines = [raw_lines[j - 1] for j in sorted(idxs)]
    raw_txt = "\n".join(joined_lines)
    unhyph = re.sub(r"-\s*\n\s*", "", raw_txt)
    unhyph = re.sub(r"-\s+\[?", "", unhyph)
    return norm_ascii(raw_txt + " " + unhyph)


def load_item_index(es: dict[str, list[dict[str, Any]]]) -> tuple[dict[tuple[str, str], list[str]], dict[str, dict[str, Any]]]:
    by_hg: dict[tuple[str, str], list[str]] = {}
    by_key: dict[str, dict[str, Any]] = {}
    for t, slist in es.items():
        for si, s in enumerate(slist):
            k_s = f"{t}|{si}|sense|0"
            rec_s = {"h": t, "r": str(s.get("r", "")), "hpp": str(s.get("hpp", "")), "g": str(s.get("g", ""))}
            by_key[k_s] = rec_s
            if len(t) >= 2:
                by_hg.setdefault((t, rec_s["g"][:40]), []).append(k_s)
            else:
                by_hg.setdefault((t, rec_s["g"][:40]), []).append(k_s)
            for sk in ("ex",):
                for idx, e in enumerate(s.get(sk) or []):
                    k_e = f"{t}|{si}|{sk}|{idx}"
                    rec_e = {"h": str(e.get("h", "")), "r": str(e.get("r", "")), "hpp": str(e.get("hpp", "")), "g": str(e.get("g", ""))}
                    by_key[k_e] = rec_e
                    by_hg.setdefault((rec_e["h"], rec_e["g"][:40]), []).append(k_e)
    return by_hg, by_key


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=pm.DEFAULT_MD)
    ap.add_argument("--stage2-bundle", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_stage2/maciver1926.json.gz"))
    ap.add_argument("--legacy-stage2-bundle", type=Path, default=None)
    ap.add_argument("--bundle", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_stage2b/maciver1926.json.gz"))
    ap.add_argument("--tsv1926", type=Path, default=pm.DEFAULT_TSV_1926)
    ap.add_argument("--core-chars", type=Path, default=pm.DEFAULT_CORE_CHARS)
    ap.add_argument("--dsh-dir", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_dsh"))
    ap.add_argument("--verdicts", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_lowfreq_verdicts.jsonl"))
    ap.add_argument("--hw-queue", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_hw_suspect_enriched.jsonl"))
    ap.add_argument("--hw-verdicts", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_hw_verdicts.jsonl"))
    ap.add_argument("--corrections", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/data/maciver1926/corrections.tsv"))
    ap.add_argument("--write-hw-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    base_map, _ = am.build_mac_lexicon(args.tsv1926, args.core_chars)

    # Preserve existing char_syl_ocr rows
    kept_lines: list[str] = ["kind\tkey\tfield\tfrom_val\tto_val\tpattern\tnote"]
    if args.corrections.exists():
        for ln in args.corrections.read_text(encoding="utf-8").splitlines():
            if not ln.strip() or ln.startswith("#") or ln.startswith("kind\t"):
                continue
            if ln.startswith("char_syl_ocr\t"):
                kept_lines.append(ln)

    # Build hw_char_patch rows (official ERRATA + programmatically validated Layer 3B hw_verdicts)
    hw_patch_by_line: dict[int, tuple[str, str, str]] = {}
    for lno, old_c, new_c, note in OFFICIAL_ERRATA_HW:
        hw_patch_by_line[lno] = (old_c, new_c, note)

    hw_ok = 0
    hw_rej = 0
    hw_skip_errata = 0
    if args.hw_queue.exists() and args.hw_verdicts.exists():
        q_hw = {
            json.loads(l)["key"]: json.loads(l)
            for l in args.hw_queue.read_text(encoding="utf-8").splitlines()
            if l.strip()
        }
        seen_hw: set[str] = set()
        for ln in args.hw_verdicts.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                v = json.loads(ln)
            except json.JSONDecodeError:
                continue
            k = str(v.get("key") or "")
            if k in seen_hw:
                continue
            seen_hw.add(k)
            if v.get("action") != "fix" or v.get("confidence") != "high":
                continue
            src = q_hw.get(k)
            nh = str(v.get("new_h") or "").strip()
            lno = int(src.get("line") or 0) if src else 0
            if not src or len(nh) != 1 or nh == src["h"] or lno <= 0:
                hw_rej += 1
                continue
            if lno in hw_patch_by_line:
                hw_skip_errata += 1
                continue
            alt_bases = [pr._split_hpp_bt(a.strip())[0] for a in str(src.get("hpp", "")).split("/") if a.strip()]
            if alt_bases and any(am.is_mac_compatible(nh, ab, base_map) for ab in alt_bases):
                reason = re.sub(r"[\t\r\n]+", " ", str(v.get("reason", ""))[:40])
                hw_patch_by_line[lno] = (str(src["h"]), nh, f"hw3b:{reason}")
                hw_ok += 1
            else:
                hw_rej += 1

    for lno in sorted(hw_patch_by_line):
        old_c, new_c, note = hw_patch_by_line[lno]
        kept_lines.append(f"hw_char_patch\tL{lno}\th\t{old_c}\t{new_c}\t\t{note}")

    print(
        f"=== HW CHAR PATCHES === official_errata={len(OFFICIAL_ERRATA_HW)}, "
        f"hw3b_ok={hw_ok}, hw3b_rej={hw_rej}, hw3b_skip_errata={hw_skip_errata}, total={len(hw_patch_by_line)}"
    )

    if args.write_hw_only:
        if not args.dry_run:
            args.corrections.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")
            print(f"Wrote {len(kept_lines)-1:,} rules (char_syl_ocr + hw_char_patch) to {args.corrections}")
        return

    raw_lines = args.md.read_text(encoding="utf-8").splitlines()
    b_stage2 = json.loads(gzip.decompress(args.stage2_bundle.read_bytes()).decode("utf-8"))
    b_target = json.loads(gzip.decompress(args.bundle.read_bytes()).decode("utf-8"))
    _s2_hg, s2_by_key = load_item_index(b_stage2["entries"])
    leg_by_key: dict[str, dict[str, Any]] = {}
    if args.legacy_stage2_bundle and args.legacy_stage2_bundle.exists():
        b_leg = json.loads(gzip.decompress(args.legacy_stage2_bundle.read_bytes()).decode("utf-8"))
        _, leg_by_key = load_item_index(b_leg["entries"])
    tgt_by_hg, tgt_by_key = load_item_index(b_target["entries"])

    def resolve_target_keys(orig_key: str, shard_name: str = "") -> list[str]:
        if shard_name in {"shard_1", "shard_2"} and orig_key in leg_by_key:
            src = leg_by_key[orig_key]
            hits = tgt_by_hg.get((src["h"], src["g"][:40]), [])
            if hits:
                return hits
        if orig_key in tgt_by_key:
            # Verify not a shifted different entry if legacy exists
            if shard_name in {"shard_1", "shard_2"} and orig_key in leg_by_key:
                if leg_by_key[orig_key]["g"][:30] != tgt_by_key[orig_key]["g"][:30]:
                    return []
            return [orig_key]
        src = s2_by_key.get(orig_key) or leg_by_key.get(orig_key)
        if not src:
            return []
        hits = tgt_by_hg.get((src["h"], src["g"][:40]), [])
        if hits:
            return hits
        return []

    patch_rows: dict[tuple[str, str], tuple[str, str, str]] = {}

    # 1. Layer 3A (dsh shards)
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
            shard_name = out_p.parent.name
            first_key = str(tkeys[0])
            if shard_name in {"shard_1", "shard_2"}:
                orig = leg_by_key.get(first_key) or s2_by_key.get(first_key) or tgt_by_key.get(first_key)
            else:
                orig = s2_by_key.get(first_key) or tgt_by_key.get(first_key) or leg_by_key.get(first_key)
            if not orig:
                s3a["rej_missing_key"] += 1
                continue
            new_h_s = re.sub(r"[\t\r\n]+", " ", str(rec["new_h"])).strip() if rec.get("new_h") is not None else orig["h"]
            new_r_s = re.sub(r"[\t\r\n]+", " ", str(rec["new_r"])).strip() if rec.get("new_r") is not None else orig["r"]
            new_g_s = re.sub(r"[\t\r\n]+", " ", str(rec["new_g"])).strip() if rec.get("new_g") is not None else orig["g"]

            old_words = set(norm_ascii(w) for w in WORD_RE.findall(orig["g"]))
            old_hyph_prefs = [norm_ascii(m.group(1)) for m in re.finditer(r"([a-z]{2,})-(?:\s|$|\)|\.|,)", orig["g"], re.I)]
            new_words = [norm_ascii(w) for w in WORD_RE.findall(new_g_s)]
            added_words = [w for w in new_words if w not in old_words]
            if added_words:
                def _attested(w: str) -> bool:
                    if w in blob or w in blob_alnum or w[:-1] in blob:
                        return True
                    for pref in old_hyph_prefs:
                        if w.startswith(pref) and len(w) > len(pref):
                            if w[len(pref):] in blob or w[len(pref):] in blob_alnum:
                                return True
                    return False
                frac = sum(1 for w in added_words if _attested(w)) / len(added_words)
                if frac < 0.85:
                    s3a["rej_unattested"] += 1
                    if len(rej_3a) < 10:
                        rej_3a.append(f"{first_key} ({frac:.0%}): {orig['g'][:40]} -> {new_g_s[:60]}")
                    continue
            if not new_g_s:
                s3a["rej_empty_g"] += 1
                continue
            changed_hr = (new_h_s != orig["h"]) or (new_r_s != orig["r"])
            if not changed_hr and len(new_g_s) < len(orig["g"]) and ("|" not in orig["g"] and "丨" not in orig["g"] and "[" not in orig["g"]):
                s3a["rej_shrank"] += 1
                continue

            applied = False
            for tk in tkeys:
                for rt in resolve_target_keys(str(tk), shard_name=shard_name):
                    tk_orig = tgt_by_key.get(rt)
                    if not tk_orig:
                        continue
                    if new_g_s != tk_orig["g"]:
                        patch_rows[(rt, "g")] = (tk_orig["g"], new_g_s, f"dsh:{out_p.parent.name}:L{ev[0]}")
                        applied = True
                    if new_h_s and new_h_s != tk_orig["h"]:
                        # Guard: don't overwrite a single-char headword that hw_char_patch already renamed
                        if not (rt.endswith("|sense|0") and len(rt.split("|")[0]) == 1):
                            patch_rows[(rt, "h")] = (tk_orig["h"], new_h_s, f"dsh:{out_p.parent.name}:L{ev[0]}")
                            applied = True
                    if new_r_s and new_r_s != tk_orig["r"]:
                        patch_rows[(rt, "r")] = (tk_orig["r"], new_r_s, f"dsh:{out_p.parent.name}:L{ev[0]}")
                        applied = True
            if applied:
                s3a["accepted_groups"] += 1
                if len(acc_3a) < 10:
                    acc_3a.append(f"{first_key}: {orig['h']} | {orig['g'][:35]} -> {new_h_s} | {new_g_s[:55]}")
            else:
                s3a["skipped_noop_or_shifted"] += 1

    # 2. Layer 3B (lowfreq OCR Hanzi fixes)
    s3b = Counter()
    rej_3b: list[str] = []
    acc_3b: list[str] = []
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
            orig = leg_by_key.get(key) or s2_by_key.get(key) or tgt_by_key.get(key)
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
            bad = False
            for _pos, c1, c2, sy in diffs:
                sb, _ = pr._split_hpp_bt(sy)
                if not am.is_mac_compatible(c2, sb, base_map):
                    bad = True
                    break
                if am.is_mac_compatible(c1, sb, base_map):
                    bad = True
                    break
            if bad:
                s3b["rej_phon_or_protected"] += 1
                if len(rej_3b) < 12:
                    rej_3b.append(f"{key}: {old_h} -> {new_h} ({diffs}) reason={v.get('reason','')}")
                continue
            # Handle single-char headword fixes (don't match old `shard_1`/`shard_2` title shifts!)
            if key in leg_by_key and key in s2_by_key and leg_by_key[key]["h"] != s2_by_key[key]["h"]:
                orig = leg_by_key[key]
            targets = tgt_by_hg.get((old_h, orig["g"][:40]), []) or resolve_target_keys(key, shard_name="shard_1")
            if not targets:
                s3b["skipped_already_fixed_by_hw"] += 1
                continue
            for tk in targets:
                tk_orig = tgt_by_key.get(tk)
                if not tk_orig or tk_orig["h"] == new_h:
                    continue
                if (tk, "h") not in patch_rows:
                    patch_rows[(tk, "h")] = (tk_orig["h"], new_h, f"ocr3b:{re.sub(r'[\\t\\r\\n]+',' ',str(v.get('reason','')))[:40]}")
            s3b["accepted_groups"] += 1
            if len(acc_3b) < 12:
                acc_3b.append(f"{key}: {old_h} -> {new_h} ({v.get('reason','')})")

    print("\n=== LAYER 3A (dsh / context rescue) STATS ===")
    print(dict(s3a))
    for x in acc_3a[:10]:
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
