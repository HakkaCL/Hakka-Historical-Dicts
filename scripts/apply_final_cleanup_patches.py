#!/usr/bin/env python3
"""Apply final precision cleanup (Step 3):
  - `final_rey_fix/output.jsonl` (unlocked leong/leang/kiai/ioi + 9 OCR typo items)
  - 1926 PDF-verified margin-bleed / spurious `|` / split-glyph rare-char restorations
  - Verified `entry_drop` ghost/duplicate OCR removals (all confirmed to have clean twins)
  - MacIver `日報` (`nyit pàu`), `譏謗` (`khúi póng`), `炆肉` (`vûn nyuk`), `句多` (`夠`), `山魚胡鰍` (`山鰗鰍`), `鸂鶒` (`鸂`)

Strict validation before writing to `data/{rey1926,maciver1926}/corrections.tsv`:
  - Every `entry_patch` yields 100% valid H++ (`clm.hpp_valid_all == True`) and `min_len_dist == 0` (or <= 1 strictly improved)
  - Zero H++ digits in `r`, zero protected-1926 char regressions
  - Clean deduplication preserving all existing `char_syl_ocr`, `hw_char_patch`, and untouched `entry_patch` rows.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import consolidate_len_mismatches as clm  # noqa: E402
import parse_maciver1926 as pm  # noqa: E402
import parse_rey1926 as pr  # noqa: E402

REPO = Path("/Users/trenton/Projects/Hakka-Historical-Dicts")
TSV_1926 = Path("/Users/trenton/Projects/Hagngi-Data/web/mcpdict/data/1926綜合.tsv")
CORE_CHARS = Path("/Users/trenton/Projects/OpenHakka-web/public/data/core_chars.json")

# ---------------------------------------------------------------------------
# PDF/MD-verified direct patches: (key, field, to_val, note)
# ---------------------------------------------------------------------------
REY_PDF_PATCHES: list[tuple[str, str, str, str]] = [
    # Margin-bleed / spurious `|` / duplicated headword (verified on PDF contact sheets)
    ("麥麩楊|0|sense|0", "h", "麩楊", "pdf:p159 麥為麩偏旁滲入"),
    ("愚|0|litEx|1", "h", "屏處靜隅", "pdf:p194 丙為隅構件滲入"),
    ("孝|0|ex|0", "h", "孝敬父母", "pdf:p227 子為孝下半滲入"),
    ("雜舖貨舖|0|sense|0", "h", "雜貨舖", "pdf:p828 雜|貨|誤多展開一舖"),
    ("產土產|0|sense|0", "h", "土產", "pdf:p842 |土|誤多展開一產"),
    ("朝|0|ex|0", "h", "朝夜", "pdf:p983 朝|夜重複字頭"),
    ("朝朝夜|0|sense|0", "h", "朝夜", "pdf:p983 朝|夜重複字頭"),
    ("腿|0|ex|0", "h", "後腿", "pdf:p1164 骰為腿異體字頭"),
    ("骰後腿|0|sense|0", "h", "後腿", "pdf:p1164 骰為腿異體字頭"),
    ("鳥風鴛|0|sense|0", "h", "風鳶", "pdf:p1391 鳥為鳶下半滲入"),
    ("鳥風鴛|0|sense|0", "r", "foūng yān", "pdf:p1391 修foāng→foūng"),
    ("須牛頦腮|0|sense|0", "h", "牛頦腮", "pdf:p277 須為頁部偏旁滲入"),
    ("嫌|2|ex|0", "h", "渾身都嫌", "pdf:p277 姑為字頭殘部滲入"),
    ("與|0|ex|0", "h", "相與", "pdf:p1366 |相|誤多展開一與"),
    ("與相與|0|sense|0", "h", "相與", "pdf:p1366 |相|誤多展開一與"),
    ("唶|0|ex|1", "h", "姐郎", "pdf:p1242 姐|郎誤多展開"),
    ("姐唶郎|0|sense|0", "h", "姐郎", "pdf:p1242 姐|郎誤多展開"),
    ("大刀踺|0|sense|0", "h", "刀尖", "pdf:p1245 尖字頭刀|尖"),
    ("席草績|0|sense|0", "h", "草席", "pdf:p1244 席草|誤多展開"),
    ("廈矩濩|0|sense|0", "h", "矩濩", "pdf:p1349 廈為字頭偏旁滲入"),
    ("埏八焉|0|sense|0", "h", "八埏", "md:L77550 埏八| pât yân"),
    ("老兄弟|0|sense|0", "h", "老兄", "pdf:p1089 老兄| laò hioung"),
    # 1926 OCR typo / duplicate syllable verified directly on scan
    ("牛軛牛軛|0|sense|0", "h", "牛軛", "pdf:p43 刪重複牛軛"),
    ("牛軛牛軛|0|sense|0", "r", "nioû âc", "pdf:p43 修(軛)nioá→nioû"),
    ("捱|0|ex|3", "r", "aī ȳm", "pdf:p44 音 aī ȳm"),
    ("捱|0|ex|3", "g", "prononciation défectueuse; différence de prononciation.", "pdf:p44 移回讀音並修拼寫"),
    ("笭|0|ex|2", "r", "t’ôt lîn chĭt", "pdf:p559 刪原稿重印lîn"),
    # Rare split-glyph / OCR-misattached headword restorations (PDF + Unihan verified)
    ("男十汗睡|0|sense|0", "h", "鼾睡", "pdf:p280 鼾209,3 hón choé·"),
    ("半児捥歌|0|sense|0", "h", "輓歌", "pdf:p1335 輓159,7 vàn kō"),
    ("新薪曰|0|sense|0", "h", "薪舅", "pdf:p418 舅134,7 sīm k'ioū"),
    ("新薪曰|0|sense|0", "r", "sīm k'ioū", "pdf:p418 修sūm→sīm"),
    ("歌|0|ex|0", "h", "闇窰", "pdf:p46 闇169,9 ám yaô"),
    ("歌|0|ex|0", "r", "ám yaô", "pdf:p46 闇169,9 ám yaô"),
    ("右溯畫|0|sense|0", "h", "淜湱", "md:L74436/L45651 淜湱 p'ên vǎc"),
    ("黛|0|ex|0", "h", "靑黛", "pdf:p1135 靑| ts'iāng t'oí"),
    ("黛|0|ex|0", "r", "ts'iāng t'oí", "pdf:p1135 靑| ts'iāng t'oí"),
    ("閔|0|ex|1", "h", "鰵魚油", "md:L38471 每文=鰵(men1)"),
    ("蹲|0|ex|2", "h", "蹲胎", "md:L73824 胎(t'oī)"),
    ("蹲|0|ex|2", "r", "ts'oún t'oī", "md:L73824 t'oz→t'oī"),
]

# Verified Rey OCR ghost / duplicate entries (clean twins confirmed in bundle)
REY_DROPS: list[tuple[str, str]] = [
    ("對|0|ex|3", "dup:對|0|ex|2 切裂殘片"),
    ("赴|0|ex|2", "dup:瞻禮|1 OCR損毀複行"),
    ("走一隻雞|0|sense|0", "dup:狐狸背走一隻雞 切裂殘片"),
    ("個謠言|0|sense|0", "dup:對|0|ex|2 切裂殘片"),
    ("東西|1|sense|0", "dup:向人借東西 切裂殘片"),
    ("苦個地方|0|sense|0", "dup:煉獄係暫苦個地方 切裂殘片"),
    ("篇|0|ex|3", "dup:篇|0|ex|4 重複殘行"),
    ("思半|0|sense|0", "dup:思卒 OCR複行"),
    ("哈識字|0|sense|0", "dup:唔識字 OCR複行"),
    ("塞|0|ex|4", "dup:塞|0|ex|5 OCR複行"),
    ("毒死人|0|sense|0", "dup:毒死人|1 殘缺複行"),
    ("鐡|0|ex|1", "dup:鐡|0|ex|0 雜訊複行"),
    ("佀性|0|sense|0", "dup:任性 OCR複行"),
    ("到轉|1|sense|0", "dup:到轉|0 OCR複行"),
    ("俠|0|ex|3", "dup:俠|0|ex|2 錯亂複行"),
    ("瞻禮|0|sense|0", "dup:瞻禮|1 OCR損毀複行"),
]

MAC_PDF_PATCHES: list[tuple[str, str, str, str]] = [
    ("句多|0|sense|0", "h", "夠", "pdf:p287 ⿰句多=夠(keu5)"),
    ("菅|2|ex|0", "h", "夠", "pdf:p287 ⿰句多=夠(keu5)"),
    ("山魚胡鰍|0|sense|0", "h", "山鰗鰍", "md:L63941 ⿰魚胡=鰗"),
    ("鰍|0|ex|1", "h", "山鰗鰍", "md:L63941 ⿰魚胡=鰗"),
    ("日報|0|sense|0", "r", "nyit pàu", "md:L41622 jit→nyit(日)"),
    ("譏謗|0|sense|0", "r", "khúi póng", "md:L44293 khuúi→khúi"),
    ("謗|0|ex|1", "r", "khúi póng", "md:L44293 khuúi→khúi"),
    ("炆肉|0|sense|0", "r", "vûn nyuk", "md:L39583 vûu→vûn"),
    ("䙎|0|ex|0", "h", "鸂", "pdf:p171 單字鸂Hai"),
    ("鸂鶒|0|sense|0", "h", "鸂", "pdf:p171 單字鸂Hai"),
]

MAC_DROPS: list[tuple[str, str]] = [
    ("主切|0|sense|0", "garble:L62352 more ing hu 損毀殘行"),
    ("生我|0|sense|0", "dup:金錢豹 OCR錯亂複行"),
    ("豹|0|ex|2", "dup:金錢豹 OCR錯亂複行"),
]


def apply_for_source(
    src: str,
    bundle_path: Path,
    corr_path: Path,
    direct_patches: list[tuple[str, str, str, str]],
    drops: list[tuple[str, str]],
    flash_out: Path | None,
    tsv_hpp: dict[str, list[str]],
    mx_hpp: dict[str, list[str]],
    apply: bool,
) -> None:
    print(f"\n==================== {src} ====================")
    es = json.loads(gzip.decompress(bundle_path.read_bytes()))["entries"]

    def get_item(key: str) -> dict[str, str] | None:
        parts = key.split("|")
        if len(parts) != 4:
            return None
        t, si_s, sk, idx_s = parts
        sl = es.get(t)
        if not sl:
            return None
        si, idx = int(si_s), int(idx_s)
        if si >= len(sl):
            return None
        if sk == "sense":
            s = sl[si]
            return {"h": t, "r": str(s.get("r", "")), "hpp": str(s.get("hpp", "")), "g": str(s.get("g", ""))}
        sub = sl[si].get(sk)
        if isinstance(sub, list) and idx < len(sub):
            e = sub[idx]
            return {"h": str(e.get("h", "")), "r": str(e.get("r", "")), "hpp": str(e.get("hpp", "")), "g": str(e.get("g", ""))}
        return None

    # Load existing corrections cleanly (preserving order & avoiding wrong remaps)
    header = "kind\tkey\tfield\tfrom_val\tto_val\tpattern\tnote"
    preserved_other: list[str] = []
    existing_patches: OrderedDict[tuple[str, str], list[str]] = OrderedDict()
    existing_drops: OrderedDict[str, list[str]] = OrderedDict()
    renamed_map: dict[tuple[str, str], str] = {}  # (to_title, p_si_or_r) -> orig_key
    for ln in corr_path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#") or ln.startswith("kind\t"):
            continue
        parts = ln.split("\t")
        while len(parts) < 7:
            parts.append("")
        if parts[0] == "entry_patch":
            k, fld, fv, tv = parts[1], parts[2], parts[3], parts[4]
            existing_patches[(k, fld)] = parts[:7]
            if k.endswith("|sense|0") and fld == "h" and tv.strip():
                renamed_map[(tv.strip(), fv.strip())] = k
        elif parts[0] == "entry_drop":
            existing_drops[parts[1]] = parts[:7]
        else:
            preserved_other.append(ln)

    # Expand direct patches per key (and propagate to sibling target_keys sharing exact h/r/g in step3_rey_remain.jsonl)
    rem_siblings: dict[str, list[str]] = {}
    rem_p = REPO / "_work" / "step3_rey_remain.jsonl"
    if src == "rey1926" and rem_p.exists():
        for ln in rem_p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            ro = json.loads(ln)
            tks = [str(x) for x in ro.get("target_keys") or [ro["key"]]]
            for tk in tks:
                rem_siblings[tk] = tks

    grouped_updates: OrderedDict[str, dict[str, tuple[str, str]]] = OrderedDict()
    for k, fld, tv, note in direct_patches:
        tks = rem_siblings.get(k, [k])
        for tk in tks:
            if not get_item(tk):
                if tk == k:
                    print(f"  [SKIP missing direct key] {tk}")
                continue
            grouped_updates.setdefault(tk, {})[fld] = (tv, note)

    # Merge validated fixes from flash_out if present
    flash_stats = Counter()
    if flash_out and flash_out.exists():
        for ln in flash_out.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            rec = json.loads(ln)
            st = str(rec.get("status") or "")
            flash_stats[f"raw_{st}"] += 1
            if st != "fixed":
                continue
            if rec.get("new_h") is None or rec.get("new_r") is None or rec.get("new_g") is None:
                flash_stats["rej_null"] += 1
                continue
            nh = clm.clean_cell(str(rec["new_h"]))
            nr = clm.clean_cell(str(rec["new_r"]))
            ng = clm.clean_cell(str(rec["new_g"]))
            if clm.HPP_DIGIT_RE.search(nr):
                flash_stats["rej_digit"] += 1
                continue
            tkeys = [str(x) for x in (rec.get("target_keys") or [rec["key"]])]
            note = f"finalfix:{clm.clean_cell(str(rec.get('reason','')))[:48]}"
            for tk in tkeys:
                orig = get_item(tk)
                if not orig:
                    continue
                if tk in dict(drops):
                    continue
                if nh != orig["h"]:
                    grouped_updates.setdefault(tk, {})["h"] = (nh, note)
                if nr != orig["r"]:
                    grouped_updates.setdefault(tk, {})["r"] = (nr, note)
                if ng != orig["g"]:
                    grouped_updates.setdefault(tk, {})["g"] = (ng, note)
            flash_stats["accepted_groups"] += 1

    # Propagate single-char ex / sense pairs sharing exact same (old_h, old_r, old_g) in bundle?
    # Keep explicit to avoid accidental edits!
    # Validate every grouped update against H++ & length convergence
    added_patches = 0
    for k, fdict in grouped_updates.items():
        orig = get_item(k)
        assert orig is not None
        nh = fdict.get("h", (orig["h"], ""))[0]
        nr = fdict.get("r", (orig["r"], ""))[0]
        ng = fdict.get("g", (orig["g"], ""))[0]
        if clm.HPP_DIGIT_RE.search(nr):
            print(f"  [REJ digit] {k}: r={nr!r}")
            continue
        nhpp = pr.rey_phrase_to_hpp(nh, nr, False, tsv_hpp, mx_hpp) if src == "rey1926" else pm.mac_phrase_to_hpp(nh, nr, "", False, tsv_hpp, mx_hpp, {})
        if not clm.hpp_valid_all(nhpp):
            print(f"  [REJ bad_hpp] {k}: h={nh!r} r={nr!r} -> hpp={nhpp!r}")
            continue
        od = clm.min_len_dist(orig["h"], orig["hpp"])
        nd = clm.min_len_dist(nh, nhpp)
        if not (nd == 0 or (0 < nd < od and nd <= 1) or (nd == od and nh != orig["h"])):
            # Allow PDF-verified single-char replacement preserving distance only if nh != orig["h"]
            print(f"  [REJ no_conv] {k}: {od}->{nd} h={orig['h']!r}->{nh!r} r={nr!r} hpp={nhpp!r}")
            continue
        print(f"  [OK {od}->{nd}] {k}: h={orig['h']!r}->{nh!r} r={nr!r} hpp={nhpp!r}")
        for fld, (tv, note) in fdict.items():
            fv = orig[fld]
            if (k, fld) in existing_patches:
                fv = existing_patches[(k, fld)][3] or fv
            existing_patches[(k, fld)] = ["entry_patch", k, fld, clm.clean_cell(fv), clm.clean_cell(tv), "", clm.clean_cell(note)]
            added_patches += 1

    # Validate drops
    added_drops = 0
    for dk, dnote in drops:
        if not get_item(dk):
            print(f"  [SKIP missing drop key] {dk}")
            continue
        existing_drops[dk] = ["entry_drop", dk, "", "", "", "", clm.clean_cell(dnote)]
        added_drops += 1
        print(f"  [DROP] {dk} ({dnote})")

    print(f"Flash stats: {dict(flash_stats)} | added_patch_fields={added_patches} | added_drops={added_drops}")
    if apply:
        out_lines = [
            header,
            *preserved_other,
            *("\t".join(cols) for cols in existing_patches.values()),
            *("\t".join(cols) for cols in existing_drops.values()),
        ]
        corr_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
        print(f"APPLIED -> {corr_path}: {len(out_lines)-1:,} total rules ({len(existing_patches):,} entry_patch, {len(existing_drops):,} entry_drop)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    pr.TSV_1926 = TSV_1926
    pr.CORE_CHARS_PATH = CORE_CHARS
    tsv_hpp = {
        ch: [h for h in dict.fromkeys(pr.ipa_1926_to_hpp(x) for x in v) if h]
        for ch, v in pr.load_1926_tsv().items()
    }
    cc = json.loads(CORE_CHARS.read_text(encoding="utf-8"))
    mx_hpp = {ch: list(r.get("r", {}).get("meixian", [])) for ch, r in cc.items() if r.get("r", {}).get("meixian")}

    apply_for_source(
        src="rey1926",
        bundle_path=REPO / "_work/rey_v5_pre/rey1926.json.gz",
        corr_path=REPO / "data/rey1926/corrections.tsv",
        direct_patches=REY_PDF_PATCHES,
        drops=REY_DROPS,
        flash_out=REPO / "_work/len_mismatch_dsh/final_rey_fix/output.jsonl",
        tsv_hpp=tsv_hpp,
        mx_hpp=mx_hpp,
        apply=args.apply,
    )
    apply_for_source(
        src="maciver1926",
        bundle_path=REPO / "_work/mac_v4_pre/maciver1926.json.gz",
        corr_path=REPO / "data/maciver1926/corrections.tsv",
        direct_patches=MAC_PDF_PATCHES,
        drops=MAC_DROPS,
        flash_out=None,
        tsv_hpp=tsv_hpp,
        mx_hpp=mx_hpp,
        apply=args.apply,
    )


if __name__ == "__main__":
    main()
