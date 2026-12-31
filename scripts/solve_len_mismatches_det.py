#!/usr/bin/env python3
"""Conservative phonology-verified deterministic solver for clear length-mismatch cases,
plus sharding of remaining hard items for parallel Flash subagents.

Reads:
  - `_work/len_mismatch_dsh/rey_01/{input,output}.jsonl` (keeps strictly verified `rey_01` items)
  - `_work/len_mismatch_dsh/rey_02..rey_10/input.jsonl`
  - `_work/len_mismatch_dsh/mac_01..mac_05/input.jsonl`

Writes:
  - `_work/len_mismatch_dsh/rey_det/{input,output}.jsonl`
  - `_work/len_mismatch_dsh/mac_det/{input,output}.jsonl`
  - `_work/len_mismatch_dsh/flash_rey_01..NN/input.jsonl`
  - `_work/len_mismatch_dsh/flash_mac_01..MM/input.jsonl`
"""

from __future__ import annotations

import json
import math
import re
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import audit_maciver1926_ocr as am  # noqa: E402
import audit_rey1926_ocr as ao  # noqa: E402
import consolidate_len_mismatches as clm  # noqa: E402
import parse_maciver1926 as pm  # noqa: E402
import parse_rey1926 as pr  # noqa: E402

REPO = Path("/Users/trenton/Projects/Hakka-Historical-Dicts")
ROOT = REPO / "_work" / "len_mismatch_dsh"
TSV_1926 = Path("/Users/trenton/Projects/Hagngi-Data/web/mcpdict/data/1926綜合.tsv")
CORE_CHARS = Path("/Users/trenton/Projects/OpenHakka-web/public/data/core_chars.json")

HAN_RE = pr.HAN_RE
PAREN_RE = re.compile(r"[（(][^）)]*[）)]")
HPP_DIGIT_RE = re.compile(r"\b[a-z]+[1235678]\b", re.I)

GLOSS_ALLOWLIST = {
    "il", "elle", "ils", "elles", "le", "la", "les", "un", "une", "des", "de", "du",
    "au", "aux", "en", "à", "ce", "cet", "cette", "se", "ne", "pas", "qui", "que",
    "on", "et", "ou", "est", "sont", "pour", "par", "sur", "avec", "dans", "sans",
    "tout", "tous", "plus", "bien", "très", "faire", "avoir", "être", "dit", "comme",
    "mais", "si",
    "ten", "one", "two", "three", "four", "five", "the", "a", "an", "to", "of", "in",
    "is", "are", "was", "were", "be", "it", "he", "she", "we", "they", "you", "not",
    "no", "for", "with", "from", "by", "at", "as", "if", "or", "and", "but", "feet",
    "make", "man", "men", "person", "people", "water", "house", "thing", "very",
    "much", "many", "all", "some", "any", "this", "that", "his", "her", "its", "my",
    "your", "our", "their", "when", "where", "what", "who", "which", "how", "why",
}

UNACCENTED_DANGER_PULL = {
    "la", "le", "les", "de", "du", "des", "un", "une", "en", "et", "ou", "on", "il",
    "to", "of", "in", "on", "at", "is", "an", "or", "as", "if", "he", "it", "we", "by",
    "so", "no", "be", "do", "go", "up", "a",
}


def matching_alt(hpp: str, n_han: int) -> list[str] | None:
    for a in hpp.split("/"):
        ts = [t for t in a.strip().split() if t]
        if len(ts) == n_han:
            return ts
    return None


def compute_hpp(
    src: str,
    h: str,
    r: str,
    hw_rom: str,
    tsv_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    mac_hw_hpp: dict[str, list[str]],
) -> str:
    if src == "rey1926":
        return pr.rey_phrase_to_hpp(h, r, False, tsv_hpp, mx_hpp)
    prim = hw_rom.split(",")[0].strip().split()[0] if hw_rom.strip() else ""
    return pm.mac_phrase_to_hpp(h, r, prim, False, tsv_hpp, mx_hpp, mac_hw_hpp)


def phon_score(src: str, chars: list[str], syls: list[str], idxs: list[int], bm: dict[str, set[str]]) -> float:
    if not idxs or len(chars) != len(syls):
        return 0.0
    fn = ao.is_compatible if src == "rey1926" else am.is_mac_compatible
    hits = sum(1 for i in idxs if fn(chars[i], pr._split_hpp_bt(syls[i])[0], bm))
    return hits / len(idxs)


def try_det_fix(
    item: dict[str, Any],
    tsv_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    mac_hw_hpp: dict[str, list[str]],
    bm: dict[str, set[str]],
) -> dict[str, Any] | None:
    src = item["src"]
    h = str(item["h"])
    r = str(item["r"])
    g = str(item["g"])
    cat = str(item["cat"])
    hw_c = str(item.get("hw_char") or "")
    hw_r = str(item.get("hw_rom") or "")
    chars = HAN_RE.findall(h)
    n_han = len(chars)
    if n_han == 0:
        return None
    line_no = int(item.get("line") or item.get("hw_line") or 0)
    ev = [line_no] if line_no > 0 else []
    if item.get("hw_line") and int(item["hw_line"]) > 0 and int(item["hw_line"]) not in ev:
        ev.append(int(item["hw_line"]))

    def _emit(nh: str, nr: str, ng: str, rule: str, reason: str) -> dict[str, Any]:
        return {
            "key": item["key"],
            "target_keys": item["target_keys"],
            "status": "fixed",
            "new_h": nh,
            "new_r": nr,
            "new_g": ng,
            "evidence_lines": ev,
            "reason": f"{rule}:{reason}",
        }

    # Rule A: Pull leaked reading prefix from start of g into r
    if cat in ("hpp_short", "no_hpp") and g.strip():
        g_toks = g.strip().split()
        old_n = len(item["hpp"].split("/")[0].strip().split()) if item.get("hpp") else 0
        # Avoid false pulls when `g` clearly starts with French/English prose
        for k in range(1, min(15, len(g_toks))):
            pref_toks = g_toks[:k]
            rest = " ".join(g_toks[k:]).strip()
            if len(rest) < 2 or not re.match(r"^[(\[«\"'A-Za-zÀ-ÿœæ]", rest):
                continue
            pref = " ".join(pref_toks)
            if HAN_RE.search(pref) or "|" in pref or "丨" in pref or HAN_RE.search(r):
                continue
            pref = pref.rstrip(",;:⁘")
            last_clean = pref_toks[-1].strip(".,;:?!()[]\"'⁘").lower()
            cands_r = [f"{r} {pref}".strip()]
            if "·" in pref or "•" in pref:
                cands_r.append(f"{r} {re.sub(r'[·•](?=\\S)', '· ', pref)}".strip())
            if src == "rey1926" and "-" in pref:
                # Only keep hyphenated place names untouched first; try raw first
                pass
            # Extra guard: don't blindly accept `r` tokens ending in `.` followed by `|`/`(` or odd punctuation
            # Wait: allow MacIver `c.,` / `t.` abbrevs cleanly since `mac_phrase_to_hpp` expands them
            for nr in cands_r:
                nr = nr.replace("⁘", "").strip(" ,;:")
                if src == "maciver1926" and hw_r.strip() and re.search(r"(?<![A-Za-zÀ-ÿ])[A-Za-z]\.(?!\s*\))", nr):
                    prim_hw = hw_r.split(",")[0].strip().split()[0]
                    nr = pm.expand_rom_abbrev(nr, prim_hw)
                if HPP_DIGIT_RE.search(nr):
                    continue
                nhpp = compute_hpp(src, h, nr, "", tsv_hpp, mx_hpp, mac_hw_hpp) if src == "maciver1926" else compute_hpp(src, h, nr, hw_r, tsv_hpp, mx_hpp, mac_hw_hpp)
                if not clm.hpp_valid_all(nhpp):
                    continue
                syls = matching_alt(nhpp, n_han)
                if not syls:
                    continue
                added_idxs = list(range(min(old_n, n_han), n_han)) if old_n > 0 else list(range(n_han))
                if not added_idxs:
                    continue
                sc_added = phon_score(src, chars, syls, added_idxs, bm)
                sc_all = phon_score(src, chars, syls, list(range(n_han)), bm)
                # Stricter bar when the last pulled token is an unaccented common gloss word
                req = 1.0 if last_clean in UNACCENTED_DANGER_PULL else 0.8
                if sc_added >= req and sc_all >= 0.75:
                    # Extra guard for single unaccented stopword: don't eat e.g. `un` / `la` / `to`
                    # unless the exact character matches its aligned syllable AND remaining g isn't broken
                    if last_clean in UNACCENTED_DANGER_PULL and pref_toks[-1] == last_clean and rest[:1].islower():
                        # If `rest` starts with a French noun right after `le/la/de/un/des/les`, skip!
                        if last_clean in {"le", "la", "les", "un", "une", "des", "de", "du", "the", "a", "an"}:
                            continue
                    return _emit(h, nr, rest, "detA", f"自g移回{k}詞至r")

    # Rule B: Restore dropped headword ditto `|` in h (requires `|` or `丨` in context + 100% phonology,
    # and never double-attach `hw_c` when `h` already contains `hw_c`)
    if cat == "hpp_long" and hw_c and hw_c not in h and item.get("hpp"):
        ctx_blob = "\n".join(item.get("context") or [])
        if "|" in ctx_blob or "丨" in ctx_blob:
            syls_base = item["hpp"].split("/")[0].strip().split()
            if len(syls_base) == n_han + 1:
                for label, ch_cand in (("前", hw_c + h), ("後", h + hw_c)):
                    nhpp = compute_hpp(src, ch_cand, r, hw_r, tsv_hpp, mx_hpp, mac_hw_hpp)
                    if not clm.hpp_valid_all(nhpp):
                        continue
                    c_chars = HAN_RE.findall(ch_cand)
                    syls = matching_alt(nhpp, len(c_chars))
                    if syls and phon_score(src, c_chars, syls, list(range(len(c_chars))), bm) == 1.0:
                        return _emit(ch_cand, r, g, "detB", f"{label}補字頭{hw_c}")

    # Rule C: Peel 1..2 leaked foreign gloss words from end of r into start of g
    if cat == "hpp_long" and r.strip():
        rtoks = r.strip().split()
        for k in (1, 2):
            if len(rtoks) <= k:
                continue
            peeled = rtoks[-k:]
            if not all(t.strip(".,;:?!()[]\"'").lower() in GLOSS_ALLOWLIST for t in peeled):
                continue
            # Also skip if peeled token has a Hakka tone accent not matching French/English
            nr = " ".join(rtoks[:-k]).strip()
            ng = (" ".join(peeled) + " " + g.strip()).strip()
            if HPP_DIGIT_RE.search(nr):
                continue
            nhpp = compute_hpp(src, h, nr, hw_r, tsv_hpp, mx_hpp, mac_hw_hpp)
            if not clm.hpp_valid_all(nhpp):
                continue
            syls = matching_alt(nhpp, n_han)
            if syls and phon_score(src, chars, syls, list(range(n_han)), bm) >= 0.8:
                return _emit(h, nr, ng, "detC", f"移回外語詞{' '.join(peeled)}至g")

    # Rule D: MacIver single-letter abbreviation expansion (`t.`, `y.`, `k`, `p.`, `n.`)
    if src == "maciver1926" and r.strip():
        toks = r.strip().split()
        prim_hw = hw_r.split(",")[0].strip().split()[0].lower() if hw_r.strip() else ""
        changed = False
        new_toks = list(toks)
        for i, tok in enumerate(new_toks):
            m_ab = re.match(r"^([A-Za-z])(\.?)$", tok)
            if not m_ab:
                continue
            ch_l = m_ab.group(1).lower()
            has_dot = bool(m_ab.group(2))
            if not has_dot and ch_l in {"a", "m", "o", "i", "u", "n"}:
                # Careful: bare `m` = 唔, `a` = 阿/啊; only expand dotted `m.`/`a.` or non-syllable bare letter
                continue
            # Candidate expansions: hw_rom primary if initial matches, plus earlier full syllables in same phrase with same initial
            cands_exp: list[str] = []
            if prim_hw and prim_hw[0] == ch_l and len(prim_hw) >= 2:
                cands_exp.append(prim_hw)
            for j in range(len(new_toks)):
                if j == i:
                    continue
                other = re.sub(r"[^A-Za-zÀ-ÿ\u0300-\u036f']", "", new_toks[j]).lower()
                if len(other) >= 2 and other[0] == ch_l and other not in cands_exp:
                    cands_exp.append(other)
            if not cands_exp:
                continue
            for exp in cands_exp:
                trial = list(new_toks)
                trial[i] = exp
                nr = " ".join(trial)
                nhpp = compute_hpp(src, h, nr, hw_r, tsv_hpp, mx_hpp, mac_hw_hpp)
                if not clm.hpp_valid_all(nhpp):
                    continue
                syls = matching_alt(nhpp, n_han)
                if syls and phon_score(src, chars, syls, list(range(n_han)), bm) >= 0.8:
                    new_toks = trial
                    changed = True
                    break
        if changed:
            return _emit(h, " ".join(new_toks), g, "detD", "展開單字母縮寫")

    return None


def main() -> None:
    pr.TSV_1926 = TSV_1926
    pr.CORE_CHARS_PATH = CORE_CHARS
    tsv_hpp = {
        ch: [h for h in dict.fromkeys(pr.ipa_1926_to_hpp(x) for x in v) if h]
        for ch, v in pr.load_1926_tsv().items()
    }
    cc = json.loads(CORE_CHARS.read_text(encoding="utf-8"))
    mx_hpp = {ch: list(r.get("r", {}).get("meixian", [])) for ch, r in cc.items() if r.get("r", {}).get("meixian")}
    rey_bm, _ = ao.build_lexicon(TSV_1926, CORE_CHARS)
    mac_bm, _ = am.build_mac_lexicon(TSV_1926, CORE_CHARS)

    mac_hw_hpp: dict[str, list[str]] = {}
    hw_p = REPO / "_work" / "maciver_v3_pre" / "headwords.jsonl"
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

    # 1. Identify rey_01 keys that already pass strict verification (keep in rey_01!)
    r1_dir = ROOT / "rey_01"
    r1_inputs = {json.loads(l)["key"]: json.loads(l) for l in (r1_dir / "input.jsonl").read_text().splitlines() if l.strip()}
    r1_outputs = {json.loads(l)["key"]: json.loads(l) for l in (r1_dir / "output.jsonl").read_text().splitlines() if l.strip()}
    r1_keep_keys: set[str] = set()
    r1_retry_items: list[dict[str, Any]] = []
    for k, inp in r1_inputs.items():
        out = r1_outputs.get(k)
        if not out:
            r1_retry_items.append(inp)
            continue
        if out.get("status") == "already_ok":
            r1_keep_keys.add(k)
            continue
        if out.get("status") == "fixed" and out.get("new_h") and out.get("new_r") and out.get("new_g"):
            nr = clm.clean_cell(str(out["new_r"]))
            nh = clm.clean_cell(str(out["new_h"]))
            if not HPP_DIGIT_RE.search(nr):
                nhpp = compute_hpp("rey1926", nh, nr, str(inp.get("hw_rom") or ""), tsv_hpp, mx_hpp, {})
                if clm.hpp_valid_all(nhpp) and clm.min_len_dist(nh, nhpp) == 0:
                    r1_keep_keys.add(k)
                    continue
        r1_retry_items.append(inp)
    print(f"rey_01: keep={len(r1_keep_keys)}, retry={len(r1_retry_items)}")

    # 2. Gather items to solve
    rey_todo = list(r1_retry_items)
    for i in range(2, 11):
        p = ROOT / f"rey_{i:02d}" / "input.jsonl"
        rey_todo.extend(json.loads(l) for l in p.read_text().splitlines() if l.strip())

    mac_todo: list[dict[str, Any]] = []
    for i in range(1, 6):
        p = ROOT / f"mac_{i:02d}" / "input.jsonl"
        mac_todo.extend(json.loads(l) for l in p.read_text().splitlines() if l.strip())

    # Clean old det / flash dirs
    for old in list(ROOT.glob("flash_*")) + [ROOT / "rey_det", ROOT / "mac_det"]:
        if old.exists():
            shutil.rmtree(old)

    def run_source(src: str, todo: list[dict[str, Any]], det_name: str, flash_prefix: str, bm: dict[str, set[str]], mhh: dict[str, list[str]], target_shard_size: int = 95) -> None:
        det_in: list[dict[str, Any]] = []
        det_out: list[dict[str, Any]] = []
        remain: list[dict[str, Any]] = []
        rule_cnt = Counter()
        for item in todo:
            res = try_det_fix(item, tsv_hpp, mx_hpp, mhh, bm)
            if res is not None:
                det_in.append(item)
                det_out.append(res)
                rule_cnt[res["reason"].split(":", 1)[0]] += 1
            else:
                remain.append(item)
        ddir = ROOT / det_name
        ddir.mkdir(parents=True, exist_ok=True)
        (ddir / "input.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in det_in) + ("\n" if det_in else ""), encoding="utf-8")
        (ddir / "output.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in det_out) + ("\n" if det_out else ""), encoding="utf-8")
        print(f"\n=== {src} ===")
        print(f"  todo={len(todo)} -> det_solved={len(det_out)} {dict(rule_cnt)}, remain_for_flash={len(remain)}")
        for row_i, row_o in list(zip(det_in, det_out))[:10]:
            print(f"  [DET {row_o['reason']}] {row_i['key']}: h={row_i['h']!r}->{row_o['new_h']!r} | r={row_i['r']!r}->{row_o['new_r']!r} | g={row_i['g'][:35]!r}->{row_o['new_g'][:35]!r}")

        n_shards = max(1, math.ceil(len(remain) / target_shard_size))
        per = math.ceil(len(remain) / n_shards)
        for si in range(n_shards):
            chunk = remain[si * per : (si + 1) * per]
            if not chunk:
                continue
            sdir = ROOT / f"{flash_prefix}_{si + 1:02d}"
            sdir.mkdir(parents=True, exist_ok=True)
            (sdir / "input.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in chunk) + "\n", encoding="utf-8")
            print(f"  wrote {sdir.name}: {len(chunk)} items")

    run_source("rey1926", rey_todo, "rey_det", "flash_rey", rey_bm, {}, target_shard_size=105)
    run_source("maciver1926", mac_todo, "mac_det", "flash_mac", mac_bm, mac_hw_hpp, target_shard_size=105)


if __name__ == "__main__":
    main()
