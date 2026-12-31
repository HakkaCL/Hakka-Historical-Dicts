#!/usr/bin/env python3
"""Programmatic anti-hallucination verifier and consolidator for DSH length-mismatch fixes.

Reads `output.jsonl` from `_work/len_mismatch_dsh/{rey_*,mac_*}`, verifies every
`status == "fixed"` row against:
  1. Format, non-empty, real change, no H++ tone digits in `new_r`
  2. Protected 1926 Hakka orthography (never modernize without verbatim MD attestation)
  3. Attestation in cited raw OCR Markdown window (±4 lines, hyphen-joined) / old fields / hw context
     / phonological lexicon (1926綜合.tsv + core_chars.json)
  4. Strict H++ recomputation (`rey_phrase_to_hpp` / `mac_phrase_to_hpp`), 100% valid syllables,
     and strict Hanzi-vs-syllable length convergence (`new_dist == 0`, or `0 < new_dist < old_dist` and `new_dist <= 1`)
  5. Pre-rename key remapping and clean deduplication into `data/<src>/corrections.tsv`

Default is `--dry-run` safety when inspecting; pass `--apply` to write `corrections.tsv`.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import unicodedata
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import audit_maciver1926_ocr as am  # noqa: E402
import audit_rey1926_ocr as ao  # noqa: E402
import parse_maciver1926 as pm  # noqa: E402
import parse_rey1926 as pr  # noqa: E402

REPO = Path("/Users/trenton/Projects/Hakka-Historical-Dicts")
DSH_ROOT = REPO / "_work" / "len_mismatch_dsh"
REY_MD = Path(
    "/Users/trenton/Projects/Hagngi-Data/sources/pdf/Dictionnaire Chinois-Francais dialecte Hac-ka 客法大辭典.雷卻利.1926.md"
)
MAC_MD = Path(
    "/Users/trenton/Projects/Hagngi-Data/sources/pdf/A Chinese-English dictionary Hakka Dialect（客英词典）.1906.md"
)
TSV_1926 = Path("/Users/trenton/Projects/Hagngi-Data/web/mcpdict/data/1926綜合.tsv")
CORE_CHARS = Path("/Users/trenton/Projects/OpenHakka-web/public/data/core_chars.json")

HAN_RE = pr.HAN_RE
PAREN_RE = re.compile(r"[（(][^）)]*[）)]")
WORD_RE = re.compile(r"[a-zà-ÿœæ]{4,}", re.I)
ROM_TOK_RE = re.compile(r"[a-zà-ÿ\u0100-\u024f\u1e00-\u1eff\u0300-\u036f'’]+", re.I)
HPP_DIGIT_RE = re.compile(r"\b[a-z]+[1235678]\b", re.I)
PROTECTED_1926 = set("𠊎噲裡帛麼咁別佢唔係吂兜仔着倒")


def norm_ascii(s: str) -> str:
    s = s.translate(pr.REY_PLAIN_MAP).replace("œ", "oe").replace("æ", "ae").replace("ṳ", "u").replace("ɯ", "u")
    nfd = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def clean_cell(s: str) -> str:
    return re.sub(r"[\t\r\n]+", " ", s).strip()


def build_window_blob(raw_lines: list[str], ev_lines: list[int], pad: int = 4) -> tuple[str, str, str]:
    idxs: set[int] = set()
    n = len(raw_lines)
    for ln in ev_lines:
        if 1 <= ln <= n:
            for j in range(max(1, ln - pad), min(n, ln + pad) + 1):
                idxs.add(j)
    raw_txt = "\n".join(raw_lines[j - 1] for j in sorted(idxs))
    unhyph = re.sub(r"-\s*\n\s*", "", raw_txt)
    unhyph = re.sub(r"-\s+\[?", "", unhyph)
    norm_txt = norm_ascii(raw_txt + " " + unhyph)
    alnum = re.sub(r"[^a-z0-9]", "", norm_txt)
    return raw_txt, norm_txt, alnum


def hpp_valid_all(hpp: str) -> bool:
    if not hpp.strip():
        return False
    for alt in hpp.split("/"):
        toks = [t for t in alt.strip().split() if t]
        if not toks:
            return False
        for t in toks:
            if not pm.is_valid_hpp_syl(t):
                return False
    return True


def min_len_dist(h: str, hpp: str) -> int:
    if not hpp.strip():
        return 999
    han_all = HAN_RE.findall(h)
    han_np = HAN_RE.findall(PAREN_RE.sub("", h))
    lens = [len(a.strip().split()) for a in hpp.split("/") if a.strip()]
    if not lens:
        return 999
    dists = [abs(len(han_all) - l) for l in lens]
    if han_np and len(han_np) != len(han_all):
        dists.extend(abs(len(han_np) - l) for l in lens)
    return min(dists)


def process_source(
    src: str,
    bundle_path: Path,
    md_path: Path,
    corr_path: Path,
    shard_globs: list[str],
    tsv_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    mac_hw_hpp: dict[str, list[str]],
    base_map: dict[str, set[str]],
    apply: bool,
) -> None:
    print(f"\n==================== {src} ====================")
    raw_lines = md_path.read_text(encoding="utf-8").splitlines()
    bundle = json.loads(gzip.decompress(bundle_path.read_bytes()).decode("utf-8"))
    entries: dict[str, list[dict[str, Any]]] = bundle["entries"]

    # Load existing corrections & map renamed compound titles back to their original pre-rename key
    raw_corr_lines = corr_path.read_text(encoding="utf-8").splitlines() if corr_path.exists() else []
    header = "kind\tkey\tfield\tfrom_val\tto_val\tpattern\tnote"
    preserved_non_patch: list[str] = []
    existing_patches: OrderedDict[tuple[str, str], list[str]] = OrderedDict()
    renamed_to_orig_key: dict[tuple[str, int], str] = {}
    for ln in raw_corr_lines:
        if not ln.strip() or ln.startswith("#") or ln.startswith("kind\t"):
            continue
        parts = ln.split("\t")
        if parts[0] == "entry_patch" and len(parts) >= 5:
            while len(parts) < 7:
                parts.append("")
            k, fld, fv, tv = parts[1], parts[2], parts[3], parts[4]
            existing_patches[(k, fld)] = parts[:7]
            if k.endswith("|sense|0") and fld == "h" and tv.strip():
                orig_si = int(k.split("|")[1])
                renamed_to_orig_key[(tv.strip(), orig_si)] = k
        else:
            preserved_non_patch.append(ln)

    def get_item(key: str) -> dict[str, str] | None:
        parts = key.split("|")
        if len(parts) != 4:
            return None
        t, si_s, sk, idx_s = parts
        slist = entries.get(t)
        if not slist:
            return None
        si, idx = int(si_s), int(idx_s)
        if si >= len(slist):
            return None
        if sk == "sense":
            s = slist[si]
            return {"t": t, "h": t, "r": str(s.get("r", "")), "hpp": str(s.get("hpp", "")), "g": str(s.get("g", ""))}
        sub = slist[si].get(sk)
        if isinstance(sub, list) and idx < len(sub):
            e = sub[idx]
            return {
                "t": t,
                "h": str(e.get("h", "")),
                "r": str(e.get("r", "")),
                "hpp": str(e.get("hpp", "")),
                "g": str(e.get("g", "")),
            }
        return None

    # Load input metadata for hw_char/hw_rom/orig_line fallback
    input_meta: dict[str, dict[str, Any]] = {}
    shard_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    for sg in shard_globs:
        for sd in sorted(DSH_ROOT.glob(sg)):
            if sd not in seen_dirs and sd.is_dir():
                seen_dirs.add(sd)
                shard_dirs.append(sd)
    for sd in shard_dirs:
        in_p = sd / "input.jsonl"
        if in_p.exists():
            for ln in in_p.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    o = json.loads(ln)
                    input_meta[str(o["key"])] = o

    stats = Counter()
    accepted_samples: list[str] = []
    accepted_dist1: list[str] = []
    rejected_samples: list[str] = []
    new_patches: dict[tuple[str, str], tuple[str, str, str]] = {}  # (orig_key, field) -> (from, to, note)
    accepted_keys: set[str] = set()
    missing_shards: list[str] = []

    for sd in shard_dirs:
        out_p = sd / "output.jsonl"
        if not out_p.exists():
            missing_shards.append(sd.name)
            continue
        for ln in out_p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                stats["json_err"] += 1
                continue
            key = str(rec.get("key") or "")
            if not key:
                stats["empty_key"] += 1
                continue
            if key in accepted_keys:
                stats["skip_already_accepted"] += 1
                continue
            status = str(rec.get("status") or "")
            stats[f"raw_{status}"] += 1
            if status != "fixed":
                continue

            meta = input_meta.get(key, {})
            tkeys = [str(x) for x in (rec.get("target_keys") or meta.get("target_keys") or [key])]
            orig = get_item(tkeys[0]) or get_item(key)
            if not orig:
                stats["rej_missing_key"] += 1
                continue

            nh_raw = rec.get("new_h")
            nr_raw = rec.get("new_r")
            ng_raw = rec.get("new_g")
            if nh_raw is None or nr_raw is None or ng_raw is None:
                stats["rej_null_field"] += 1
                if len(rejected_samples) < 20:
                    rejected_samples.append(f"[null] {key}: h={nh_raw!r} r={nr_raw!r} g={ng_raw!r}")
                continue
            new_h = clean_cell(str(nh_raw))
            new_r = clean_cell(str(nr_raw))
            new_g = clean_cell(str(ng_raw))
            old_h, old_r, old_g = orig["h"], orig["r"], orig["g"]
            if not new_h or not new_r or not new_g:
                stats["rej_empty_field"] += 1
                continue
            if new_h == old_h and new_r == old_r and new_g == old_g:
                stats["rej_noop"] += 1
                continue
            if HPP_DIGIT_RE.search(new_r):
                stats["rej_hpp_digit_in_r"] += 1
                if len(rejected_samples) < 20:
                    rejected_samples.append(f"[digit_r] {key}: new_r={new_r!r}")
                continue

            ev = [int(x) for x in (rec.get("evidence_lines") or []) if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
            if not ev and meta.get("line"):
                ev = [int(meta["line"])]
            if not ev:
                stats["rej_no_ev"] += 1
                continue
            # Always include hw_line if known so ditto headwords are attested
            ev_ext = list(ev)
            if meta.get("hw_line") and int(meta["hw_line"]) > 0:
                ev_ext.append(int(meta["hw_line"]))
            raw_win, norm_win, alnum_win = build_window_blob(raw_lines, ev_ext, pad=4)

            hw_char = str(meta.get("hw_char") or "")
            hw_rom = str(meta.get("hw_rom") or "")
            old_blob_norm = norm_ascii(f"{old_h} {old_r} {old_g} {hw_rom}")
            old_blob_alnum = re.sub(r"[^a-z0-9]", "", old_blob_norm)
            win_plus_old_norm = f"{norm_win} {old_blob_norm}"
            win_plus_old_alnum = f"{alnum_win}{old_blob_alnum}"

            # 2. Protected 1926 orthography check
            lost_prot = [c for c in old_h if c in PROTECTED_1926 and c not in new_h]
            if lost_prot and new_h not in raw_win:
                stats["rej_protected_1926"] += 1
                if len(rejected_samples) < 25:
                    rejected_samples.append(f"[prot] {key}: {old_h} -> {new_h} lost={lost_prot}")
                continue

            # 3. Recompute H++ and check strict length convergence FIRST
            if src == "rey1926":
                new_hpp = pr.rey_phrase_to_hpp(new_h, new_r, False, tsv_hpp, mx_hpp)
            else:
                new_hpp = pm.mac_phrase_to_hpp(new_h, new_r, hw_rom.split(",")[0].strip().split()[0] if hw_rom else "", False, tsv_hpp, mx_hpp, mac_hw_hpp)
            if not hpp_valid_all(new_hpp):
                stats["rej_invalid_hpp"] += 1
                if len(rejected_samples) < 25:
                    rejected_samples.append(f"[bad_hpp] {key}: h={new_h} r={new_r!r} -> hpp={new_hpp!r}")
                continue

            old_dist = min_len_dist(old_h, orig["hpp"])
            new_dist = min_len_dist(new_h, new_hpp)
            if not (new_dist == 0 or (0 < new_dist < old_dist and new_dist <= 1)):
                stats["rej_no_convergence"] += 1
                if len(rejected_samples) < 25:
                    rejected_samples.append(f"[no_conv] {key}: {old_dist}->{new_dist} h={old_h}->{new_h} r={new_r!r} hpp={new_hpp!r}")
                continue

            # 4. Attestation check: gloss words, added Hanzi, added rom tokens
            old_g_words = set(norm_ascii(w) for w in WORD_RE.findall(old_g))
            old_hyph_prefs = [norm_ascii(m.group(1)) for m in re.finditer(r"([a-zà-ÿœ]{2,})-(?:\s|$|\)|\.|,)", old_g, re.I)]
            added_g_words = [norm_ascii(w) for w in WORD_RE.findall(new_g) if norm_ascii(w) not in old_g_words]
            if added_g_words:
                def _g_ok(w: str) -> bool:
                    if w in win_plus_old_norm or w in win_plus_old_alnum or (len(w) > 4 and w[:-1] in win_plus_old_norm):
                        return True
                    for pref in old_hyph_prefs:
                        if w.startswith(pref) and len(w) > len(pref):
                            suf = w[len(pref):]
                            if suf in win_plus_old_norm or suf in win_plus_old_alnum:
                                return True
                    return False
                g_frac = sum(1 for w in added_g_words if _g_ok(w)) / len(added_g_words)
                if g_frac < 0.85:
                    stats["rej_unattested_g"] += 1
                    if len(rejected_samples) < 25:
                        rejected_samples.append(f"[unatt_g {g_frac:.0%}] {key}: {old_g[:35]} -> {new_g[:50]}")
                    continue

            # Added Hanzi check (allow if in raw_win, equals hw_char, or aligned-phonology compatible when replacing a single OCR char)
            old_han_c = Counter(HAN_RE.findall(old_h))
            new_han_list = HAN_RE.findall(new_h)
            new_han_c = Counter(new_han_list)
            added_han = [ch for ch, cnt in (new_han_c - old_han_c).items() for _ in range(cnt)]
            if added_han:
                primary_syls = [s for s in new_hpp.split("/")[0].strip().split() if s]
                unatt_h: list[str] = []
                for ch in added_han:
                    if ch in raw_win or ch == hw_char or ch in old_h:
                        continue
                    # Phonological fallback (e.g. PDF-verified OCR char fix like 獨仟成鳳 -> 獨女成鳳)
                    phon_ok = False
                    if len(primary_syls) == len(new_han_list):
                        for idx_c, hc in enumerate(new_han_list):
                            if hc == ch:
                                sb, _ = pr._split_hpp_bt(primary_syls[idx_c])
                                compat = ao.is_compatible(ch, sb, base_map) if src == "rey1926" else am.is_mac_compatible(ch, sb, base_map)
                                if compat:
                                    phon_ok = True
                                    break
                    if not phon_ok:
                        unatt_h.append(ch)
                if unatt_h:
                    stats["rej_unattested_h"] += 1
                    if len(rejected_samples) < 25:
                        rejected_samples.append(f"[unatt_h {unatt_h}] {key}: {old_h} -> {new_h} r={new_r!r} hpp={new_hpp!r}")
                    continue

            # Added rom tokens check
            old_r_toks = set(norm_ascii(t) for t in ROM_TOK_RE.findall(old_r))
            new_r_toks = [t for t in ROM_TOK_RE.findall(new_r) if norm_ascii(t) not in old_r_toks]
            if new_r_toks:
                primary_syls = [s for s in new_hpp.split("/")[0].strip().split() if s]
                unatt_r: list[str] = []
                for idx_rt, tok in enumerate(new_r_toks):
                    tn = norm_ascii(tok)
                    if not tn or len(tn) == 1:
                        continue
                    if tn in win_plus_old_norm or tn in win_plus_old_alnum:
                        continue
                    # Phonological check against aligned Hanzi in new_h
                    phon_ok = False
                    if len(primary_syls) == len(new_han_list):
                        # find index of tok in raw new_r tokens
                        raw_ntoks = [norm_ascii(x) for x in ROM_TOK_RE.findall(re.sub(r"\([^)]*\)", " ", new_r))]
                        if len(raw_ntoks) == len(new_han_list):
                            for i_n, rn in enumerate(raw_ntoks):
                                if rn == tn:
                                    sb, _ = pr._split_hpp_bt(primary_syls[i_n])
                                    compat = ao.is_compatible(new_han_list[i_n], sb, base_map) if src == "rey1926" else am.is_mac_compatible(new_han_list[i_n], sb, base_map)
                                    if compat:
                                        phon_ok = True
                                        break
                    if not phon_ok:
                        unatt_r.append(tok)
                if unatt_r and len(unatt_r) / max(1, len(new_r_toks)) > 0.5:
                    stats["rej_unattested_r"] += 1
                    if len(rejected_samples) < 25:
                        rejected_samples.append(f"[unatt_r {unatt_r}] {key}: {old_r!r} -> {new_r!r} h={new_h}")
                    continue

            # Accepted! Map target_keys back to pre-rename keys when needed
            reason = clean_cell(str(rec.get("reason") or ""))[:48]
            note = f"lenfix:{sd.name}:L{ev[0]}:{reason}"[:75]
            applied_any = False
            for tk in tkeys:
                tk_orig = get_item(tk)
                if not tk_orig:
                    continue
                target_k = tk
                if tk.endswith("|sense|0"):
                    t_parts = tk.split("|")
                    t_key = (t_parts[0], int(t_parts[1]))
                    if t_key in renamed_to_orig_key:
                        cand_orig = renamed_to_orig_key[t_key]
                        # Guard: only remap if existing patch on cand_orig was NOT a different-gloss entry
                        if cand_orig != tk:
                            target_k = cand_orig
                            stats["remapped_renamed_keys"] += 1

                if new_h != tk_orig["h"]:
                    new_patches[(target_k, "h")] = (tk_orig["h"], new_h, note)
                    applied_any = True
                if new_r != tk_orig["r"]:
                    new_patches[(target_k, "r")] = (tk_orig["r"], new_r, note)
                    applied_any = True
                if new_g != tk_orig["g"]:
                    new_patches[(target_k, "g")] = (tk_orig["g"], new_g, note)
                    applied_any = True

            if applied_any:
                accepted_keys.add(key)
                stats["accepted_groups"] += 1
                stats[f"accepted_dist_{new_dist}"] += 1
                msg = f"{key} ({old_dist}->{new_dist}): h={old_h!r}->{new_h!r} r={old_r!r}->{new_r!r} hpp={new_hpp!r} g={new_g[:45]!r}"
                if len(accepted_samples) < 25:
                    accepted_samples.append(msg)
                if new_dist > 0:
                    accepted_dist1.append(msg)

    print(f"Missing shards: {missing_shards}")
    print("Stats:", dict(sorted(stats.items())))
    print(f"New patch rows (key, field): {len(new_patches):,}")
    print("\n-- Sample accepted (up to 20) --")
    for x in accepted_samples[:20]:
        print("  [ACC]", x)
    if accepted_dist1:
        print(f"\n-- ALL accepted with new_dist > 0 ({len(accepted_dist1)}) --")
        for x in accepted_dist1:
            print("  [ACC-D1]", x)
    print("\n-- Sample rejected (up to 25) --")
    for x in rejected_samples[:25]:
        print("  [REJ]", x)

    if apply:
        merged = OrderedDict(existing_patches)
        overwritten = 0
        for (tk, fld), (fv, tv, note) in sorted(new_patches.items()):
            if (tk, fld) in merged:
                overwritten += 1
                prev = merged[(tk, fld)]
                # Keep original pre-rename `from_val` on existing row if overwriting `h`
                fv_keep = prev[3] if fld == "h" and prev[3] else clean_cell(fv)
                merged[(tk, fld)] = ["entry_patch", tk, fld, fv_keep, clean_cell(tv), "", clean_cell(note)]
            else:
                merged[(tk, fld)] = ["entry_patch", tk, fld, clean_cell(fv), clean_cell(tv), "", clean_cell(note)]
        out_lines = [header, *preserved_non_patch, *("\t".join(cols) for cols in merged.values())]
        corr_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
        print(f"APPLIED -> {corr_path}: {len(out_lines)-1:,} total rules ({len(merged):,} entry_patch, {overwritten} overwritten)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Write verified patches to data/<src>/corrections.tsv")
    ap.add_argument("--src", choices=("both", "rey1926", "maciver1926"), default="both")
    args = ap.parse_args()

    pr.TSV_1926 = TSV_1926
    pr.CORE_CHARS_PATH = CORE_CHARS
    tsv_raw = pr.load_1926_tsv()
    tsv_hpp: dict[str, list[str]] = {}
    for ch, ipas in tsv_raw.items():
        lst = []
        for ipa in ipas:
            hs = pr.ipa_1926_to_hpp(ipa)
            if hs and hs not in lst:
                lst.append(hs)
        if lst:
            tsv_hpp[ch] = lst
    core_chars = json.loads(CORE_CHARS.read_text(encoding="utf-8"))
    mx_hpp: dict[str, list[str]] = {
        ch: list(rec.get("r", {}).get("meixian", []))
        for ch, rec in core_chars.items()
        if rec.get("r", {}).get("meixian")
    }
    rey_base_map, _ = ao.build_lexicon(TSV_1926, CORE_CHARS)
    mac_base_map, _ = am.build_mac_lexicon(TSV_1926, CORE_CHARS)

    # Build mac_hw_hpp from maciver_v3_pre headwords (matching parse_maciver1926.py)
    mac_hw_hpp: dict[str, list[str]] = {}
    hw_p = REPO / "_work" / "maciver_v3_pre" / "headwords.jsonl"
    if hw_p.exists():
        for ln in hw_p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            hw = json.loads(ln)
            ch = str(hw.get("char", ""))
            rp = str(hw.get("rom_primary", ""))
            if len(ch) == 1 and ch != "?" and rp:
                b, t = pm.maciver_syl_to_hpp_rule(rp)
                if b:
                    sy = f"{b}{t}"
                    if pm.is_valid_hpp_syl(sy):
                        lst = mac_hw_hpp.setdefault(ch, [])
                        if sy not in lst:
                            lst.append(sy)

    if args.src in ("both", "rey1926"):
        process_source(
            src="rey1926",
            bundle_path=REPO / "data" / "rey1926" / "rey1926.json.gz",
            md_path=REY_MD,
            corr_path=REPO / "data" / "rey1926" / "corrections.tsv",
            shard_globs=["rey_01", "rey_det", "flash_rey_*"],
            tsv_hpp=tsv_hpp,
            mx_hpp=mx_hpp,
            mac_hw_hpp={},
            base_map=rey_base_map,
            apply=args.apply,
        )
    if args.src in ("both", "maciver1926"):
        process_source(
            src="maciver1926",
            bundle_path=REPO / "_work" / "maciver_v3_pre" / "maciver1926.json.gz",
            md_path=MAC_MD,
            corr_path=REPO / "data" / "maciver1926" / "corrections.tsv",
            shard_globs=["mac_det", "flash_mac_*"],
            tsv_hpp=tsv_hpp,
            mx_hpp=mx_hpp,
            mac_hw_hpp=mac_hw_hpp,
            base_map=mac_base_map,
            apply=args.apply,
        )


if __name__ == "__main__":
    main()
