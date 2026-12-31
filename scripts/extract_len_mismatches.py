#!/usr/bin/env python3
"""Extract all Hanzi-length vs H++-syllable-count mismatches from rey1926 and maciver1926,
enrich each unique (h, r, g) group with raw 1926 OCR Markdown context and governing headword
info, and shard into isolated DSH proofreading directories.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO = Path("/Users/trenton/Projects/Hakka-Historical-Dicts")
OUT_ROOT = REPO / "_work" / "len_mismatch_dsh"

HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f]")
PAREN_RE = re.compile(r"[（(][^）)]*[）)]")

REY_MD = Path(
    "/Users/trenton/Projects/Hagngi-Data/sources/pdf/Dictionnaire Chinois-Francais dialecte Hac-ka 客法大辭典.雷卻利.1926.md"
)
MAC_MD = Path(
    "/Users/trenton/Projects/Hagngi-Data/sources/pdf/A Chinese-English dictionary Hakka Dialect（客英词典）.1906.md"
)


def make_prompt(src: str, count: int, md_path: Path, shard_dir: Path) -> str:
    if src == "rey1926":
        dict_name = "雷卻利（Ch. Rey, 1926）《客法大辭典》（Dictionnaire Chinois-Français dialecte Hac-ka）"
        lang_name = "法語"
        rom_example = (
            "保持原書雷氏法式拼寫（如 `keoù má hà lè· sí ké·tzè`、`t'iēn tchòu ké· ēn`、`yt` / `ŷt`），"
            "切勿改寫成 H++ 數字聲調（`1..8`）或 MacIver 拼寫！"
        )
        typo_examples = (
            "- `ké·tzè` / `youtchòu` / `sēnts'ai` / `kéēn`：被粘連的音節加空格拆開（如 `ké· tzè`、`you tchòu`、`sēn ts'ai`、`ké· ēn`）。\n"
            "- `(ou 一 枝)`：括號錯置，實際讀音與漢字（如 `一把` / `ŷt pà`）留在 `g` 開頭或 `context` 原文中。"
        )
        protected = "𠊎、噲、裡、帛、麼、咁、別、佢、唔、係、吂、兜、仔、着、倒、堦、粮、脱、脚、爲、衆、敎"
    else:
        dict_name = "紀多納（D. MacIver, 1926）《客英大辭典》（A Chinese-English Dictionary: Hakka-Dialect）"
        lang_name = "英語"
        rom_example = (
            "保持原書 MacIver 拼寫（如 `siáu sù shòng tshiâ nán hó khwóng thài sù?`、`khó yi yùng tet`），"
            "切勿改寫成 H++ 數字聲調（`1..8`）或雷氏拼寫！"
        )
        typo_examples = (
            "- 單字母字頭縮寫（如 `t.`、`y.`、`k`、`p.`、`n.`）：結合 `hw_rom` 或同條目 `context` 重複字音還原（如 `khó yi yùng t.` → `khó yi yùng tet`；`y. m siá` → `ya m siá`；`k ket phén-yu` → `kau ket phén-yu`）。\n"
            "- 明顯 OCR 錯字（如 `rùi`→`vùi`、`hg`→`ng`、`Thjèn`→`Chhèn`、`t.h`→`tsh`）僅在漢字與 `context` 明確佐證時才修。"
        )
        protected = "𠊎、噲、裡、帛、麼、咁、別、佢、唔、係、吂、兜、仔、着、倒、堦、粮、脱、脚、爲、衆、敎"

    return f"""你是精通 {dict_name} 與早期鉛印繁體字／羅馬字 OCR 誤差的頂尖文獻校勘專家。

當前工作目錄：`{shard_dir}`
輸入隊列：`input.jsonl`（共 {count} 條獨立 `(h, r, g)` 字音長度不符或無 `hpp` 的待校對記錄，已附上 `hw_char` / `hw_rom` 與原始 OCR Markdown `context` 上下文）。
原始 OCR Markdown（唯讀，嚴禁修改）：`{md_path}`

【任務目標】
逐條審校 `input.jsonl` 中的**每一條記錄**，核對 `h`（漢字）、`r`（原書注音）、`g`（原書{lang_name}釋義）與 `context`（必要時直接查閱原始 Markdown 該行前後 ±30 行），解決以下 6 類常見問題，使漢字數與原書注音音節數準確對應：
1. **讀音後半漏進 `g` 開頭**：例如 `h="狗媽下裡四個子"`, `r="keoù má hà lè· sí"`, `g="ké·tzè la chienne..."` → 把 `ké· tzè` 移回 `new_r`，從 `new_g` 開頭刪去讀音只保留釋義。
2. **OCR 連寫音節／缺少空格**：{typo_examples}
3. **漢字漏掉同字頭符號 `|`（導致 `hpp_long`）**：例如 `亡` 字頭下 `h="種"`, `r="mông tchoìng"` → `new_h="亡種"`；或 `一名` 配 `yt miàng pīn` 實為 `一名兵`（須在 `context` 原文確有根據！）。
4. **{lang_name}釋義單詞滲入 `r` 尾端**：例如 `r="ship chhak vûi yit chhòng ten"`, `g="feet make one c."` → 把 `ten` 移回 `new_g` 開頭，使 `new_r="ship chhak vûi yit chhòng"`, `new_g="ten feet make one c."`。
5. **跨行／分欄導致漏字或讀音殘缺**：從 `context`（或原始 Markdown 相鄰行）找回真實存在的漢字或讀音；若 `context` 確有重複或誤切，一併修正 `new_h` / `new_r` / `new_g`。
6. **單條確實包含兩套並存讀音或括號註解導致數目看似不符**：若核對原文後 `h`、`r`、`g` 其實都已完整正確且無需改動，設 `"status": "already_ok"`。

【鐵律——嚴禁腦補】
1. **所有新增或修改的漢字、羅馬字音節、{lang_name}單詞，必須來自原 `h`/`r`/`g` 或 `context`/原始 Markdown 中確實出現的文字（或 `hw_char`/`hw_rom` 還原之同字頭／縮寫）**；嚴禁憑現代客語常識編造原文沒有的內容！若原文殘缺無法確定，設 `"status": "unrecoverable"`，`new_h`/`new_r`/`new_g` 均設 `null`。
2. **絕對保留 1926 年真實客語用字與異體字**：切勿把 {protected} 改寫成現代寫法。
3. **保留原書羅馬字體系**：{rom_example} 特別注意：**絕對不要在 `new_r` 裡寫 H++ 數字聲調（`1`–`8`）**！
4. **切勿刪除 `r` 中真實存在的括號異讀**（除非是錯位垃圾文字）。`new_h` 若包含括號異體字註解，非必要不改。
5. 當 `"status": "fixed"` 時，**`new_h`、`new_r`、`new_g` 三個欄位都必須填入完整字串**（無改動之欄位直接沿用輸入原值），不可填 `null`；`"evidence_lines"` 必須填入實際核對過的整數行號陣列（來自 `[L12345]` 或直接查閱原始 Markdown 之行號）。
6. 嚴禁修改 `/Users/trenton/Projects/Hagngi-Data/` 下任何檔案，也嚴禁修改當前目錄 `input.jsonl` 以外的任何正式倉庫檔案。

【建議做法】
建議先寫一段短小的 Python 腳本把 `input.jsonl` 分批印出並檢視上下文，針對疑難條目再去原始 Markdown 查閱前後 ±30 行，全部確認後生成 `output.jsonl`，並用 Python 自檢：
- `output.jsonl` 行數與 `input.jsonl` 完全相等；
- 每行都是合法 JSON，包含 `key`、`target_keys`、`status`、`new_h`、`new_r`、`new_g`、`evidence_lines`、`reason`；
- 所有 `key` 與 `input.jsonl` 一一對應且無重複；
- 所有 `status=="fixed"` 的記錄至少改動了 `h`/`r`/`g` 之一，且 `new_r` 不含 `\\b[a-z]+[1235678]\\b` 數字聲調。

【輸出格式】
在當前目錄寫入 `output.jsonl`（UTF-8，每行一個 JSON 物件）：
```json
{{"key": "<原 key>", "target_keys": ["..."], "status": "fixed|already_ok|unrecoverable", "new_h": "<string or null>", "new_r": "<string or null>", "new_g": "<string or null>", "evidence_lines": [12345], "reason": "<20字內簡短中文說明>"}}
```
完成後簡要回報 `fixed` / `already_ok` / `unrecoverable` 數量及 5 個典型修復樣例。
"""


def index_subentries(path: Path) -> tuple[dict, dict, dict, dict]:
    by_hrg: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    by_hg: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    by_pg_h: dict[tuple[int | None, str], list[dict[str, Any]]] = defaultdict(list)
    by_pg_g: dict[tuple[int | None, str], list[dict[str, Any]]] = defaultdict(list)
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        s = json.loads(ln)
        h = str(s.get("hak_expanded", "")).strip()
        r = str(s.get("rom_raw", "")).strip()
        g = str(s.get("gloss_raw", "")).strip()
        pg = s.get("book_page")
        by_hrg[(h, r, g[:40])].append(s)
        by_hg[(h, g[:30])].append(s)
        by_pg_h[(pg, h)].append(s)
        if len(g) >= 16:
            by_pg_g[(pg, g[:24].lower())].append(s)
    return by_hrg, by_hg, by_pg_h, by_pg_g


def index_headwords(path: Path) -> tuple[dict[tuple[str, int | None], list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_cp: dict[tuple[str, int | None], list[dict[str, Any]]] = defaultdict(list)
    by_c: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        hw = json.loads(ln)
        c = str(hw.get("char", "")).strip()
        pg = hw.get("book_page")
        by_cp[(c, pg)].append(hw)
        by_c[c].append(hw)
    return by_cp, by_c


def find_best_line(
    raw_lines: list[str],
    h: str,
    r: str,
    g: str,
    pg: int | None,
    hw_char: str,
    sub_idx: tuple[dict, dict, dict, dict],
    hw_by_cp: dict[tuple[str, int | None], list[dict[str, Any]]],
    hw_by_c: dict[str, list[dict[str, Any]]],
) -> tuple[int, int, str]:
    """Return (best_line_1idx, hw_line_1idx, match_method)."""
    by_hrg, by_hg, by_pg_h, by_pg_g = sub_idx
    hw_line = 0
    if hw_char:
        cands_hw = hw_by_cp.get((hw_char, pg), []) or hw_by_c.get(hw_char, [])
        if cands_hw:
            hw_line = int(cands_hw[0].get("line") or 0)

    def _pick_sub(cands: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not cands:
            return None
        if pg is not None:
            for c in cands:
                if c.get("book_page") == pg:
                    return c
        if hw_char:
            for c in cands:
                if c.get("hw_char") == hw_char:
                    return c
        return cands[0]

    def _scan_near(anchor_ln: int, hak_raw: str) -> tuple[int, int]:
        n = len(raw_lines)
        lo = max(1, anchor_ln - 2)
        hi = min(n, anchor_ln + 150)
        g_toks = [t for t in re.split(r"\W+", g.lower()) if len(t) >= 4][:4]
        h_bg = [h[i : i + 2] for i in range(max(0, len(h) - 1))] if len(h) >= 2 else [h]
        best_ln = anchor_ln
        best_sc = -1
        for ln in range(lo, hi + 1):
            txt = raw_lines[ln - 1]
            tl = txt.lower()
            sc = 0
            if g and len(g) >= 8 and g[:16].lower() in tl:
                sc += 40
            if hak_raw and len(hak_raw) >= 2 and hak_raw in txt:
                sc += 35
            if h and h in txt:
                sc += 20
            for gt in g_toks:
                if gt in tl:
                    sc += 6
            for bg in h_bg:
                if bg and bg in txt:
                    sc += 5
            if r and len(r) >= 4 and r[:10].lower() in tl:
                sc += 8
            if sc > best_sc:
                best_sc = sc
                best_ln = ln
        return best_ln, best_sc

    sub = (
        _pick_sub(by_hrg.get((h, r, g[:40]), []))
        or _pick_sub(by_hg.get((h, g[:30]), []))
        or _pick_sub(by_pg_h.get((pg, h), []))
        or (_pick_sub(by_pg_g.get((pg, g[:24].lower()), [])) if len(g) >= 16 else None)
    )
    if sub:
        sub_ln = int(sub.get("line") or 0)
        m_hid = re.search(r":L(\d+)$", str(sub.get("headword_id") or ""))
        if m_hid:
            hw_line = int(m_hid.group(1))
        if not hw_line and (sub.get("hw_char") or sub.get("headword")):
            hw_k = str(sub.get("hw_char") or sub.get("headword"))
            c_hw = hw_by_cp.get((hw_k, sub.get("book_page")), [])
            if c_hw:
                hw_line = int(c_hw[0].get("line") or 0)
        if sub_ln > 0:
            return sub_ln, hw_line, "subentry"
        if hw_line > 0:
            best_ln, best_sc = _scan_near(hw_line, str(sub.get("hak_raw") or ""))
            return best_ln, hw_line, "subentry_hw_scan" if best_sc > 0 else "subentry_hw_anchor"

    # Fallback: scan near hw_line in raw Markdown
    if hw_line > 0:
        best_ln, best_sc = _scan_near(hw_line, "")
        if best_sc > 0:
            return best_ln, hw_line, "hw_scan"
        return hw_line, hw_line, "hw_anchor"

    # Last fallback: global search for unique g prefix (>= 22 chars)
    if len(g) >= 22:
        needle = g[:24].lower()
        for ln, txt in enumerate(raw_lines, 1):
            if needle in txt.lower():
                return ln, 0, "global_g_scan"
    return 0, 0, "unmatched"


def build_context(raw_lines: list[str], line: int, hw_line: int) -> list[str]:
    n = len(raw_lines)
    if line <= 0:
        return []
    lo = max(1, line - 4)
    hi = min(n, line + 7)
    out: list[str] = []
    if hw_line > 0 and not (lo <= hw_line <= hi):
        out.append(f"[L{hw_line}] {raw_lines[hw_line - 1]}")
        out.append("...")
    for ln in range(lo, hi + 1):
        out.append(f"[L{ln}] {raw_lines[ln - 1]}")
    return out


def extract_dict(
    src: str,
    bundle_path: Path,
    sub_path: Path,
    hw_path: Path,
    md_path: Path,
    n_shards: int,
    shard_prefix: str,
) -> None:
    print(f"=== Extracting {src} ===")
    b = json.loads(gzip.decompress(bundle_path.read_bytes()).decode("utf-8"))
    entries: dict[str, list[dict[str, Any]]] = b["entries"]
    raw_lines = md_path.read_text(encoding="utf-8").splitlines()
    sub_idx = index_subentries(sub_path)
    hw_by_cp, hw_by_c = index_headwords(hw_path)

    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    cat_cnt = Counter()
    for t, sl in entries.items():
        for si, s in enumerate(sl):
            items: list[tuple[str, int, str, str, str, str, int | None]] = []
            if len(t) >= 2:
                items.append(("sense", 0, t, str(s.get("r", "")), str(s.get("hpp", "")), str(s.get("g", "")), s.get("p")))
            for sk in ("ex", "litEx"):
                for ei, e in enumerate(s.get(sk) or []):
                    items.append((sk, ei, str(e.get("h", "")), str(e.get("r", "")), str(e.get("hpp", "")), str(e.get("g", "")), s.get("p")))
            for kind, idx, h, r, hpp, g, pg in items:
                han_all = HAN_RE.findall(h)
                han_np = HAN_RE.findall(PAREN_RE.sub("", h))
                if not han_all:
                    continue
                if hpp:
                    lens = [len(a.strip().split()) for a in hpp.split("/") if a.strip()]
                    if len(han_all) in lens or (len(han_np) in lens and len(han_np) != len(han_all)):
                        continue
                    cat = "hpp_short" if lens[0] < len(han_all) else "hpp_long"
                else:
                    cat = "no_hpp"
                cat_cnt[cat] += 1
                gk = (h, r, g)
                rec = groups.get(gk)
                key = f"{t}|{si}|{kind}|{idx}"
                if rec is None:
                    rec = {
                        "h": h,
                        "r": r,
                        "hpp": hpp,
                        "g": g,
                        "han_len": len(han_all),
                        "hpp_lens": [len(a.strip().split()) for a in hpp.split("/") if a.strip()] if hpp else [],
                        "cat": cat,
                        "p": pg,
                        "target_keys": [key],
                        "hw_char": t if (len(t) == 1 and kind in {"ex", "litEx"}) else "",
                        "hw_rom": str(s.get("r", "")) if (len(t) == 1 and kind in {"ex", "litEx"}) else "",
                    }
                    groups[gk] = rec
                else:
                    rec["target_keys"].append(key)
                    if not rec["hw_char"] and len(t) == 1 and kind in {"ex", "litEx"}:
                        rec["hw_char"] = t
                        rec["hw_rom"] = str(s.get("r", ""))
                    if rec["p"] is None and pg is not None:
                        rec["p"] = pg

    # Enrich with raw Markdown line + context
    rows: list[dict[str, Any]] = []
    match_cnt = Counter()
    # Sort deterministically by (cat, p, h)
    sorted_groups = sorted(groups.values(), key=lambda x: (x["p"] or 99999, x["h"], x["r"]))
    for i, rec in enumerate(sorted_groups, 1):
        line, hw_line, method = find_best_line(
            raw_lines, rec["h"], rec["r"], rec["g"], rec["p"], rec["hw_char"], sub_idx, hw_by_cp, hw_by_c
        )
        match_cnt[method] += 1
        # If hw_char still empty, infer from matched subentry
        ctx = build_context(raw_lines, line, hw_line)
        rows.append(
            {
                "key": rec["target_keys"][0],
                "target_keys": rec["target_keys"],
                "src": src,
                "cat": rec["cat"],
                "h": rec["h"],
                "r": rec["r"],
                "hpp": rec["hpp"],
                "g": rec["g"],
                "han_len": rec["han_len"],
                "hpp_lens": rec["hpp_lens"],
                "p": rec["p"],
                "hw_char": rec["hw_char"],
                "hw_rom": rec["hw_rom"],
                "line": line,
                "hw_line": hw_line,
                "context": ctx,
            }
        )

    print(f"  total mismatch keys={sum(cat_cnt.values()):,} {dict(cat_cnt)}")
    print(f"  unique (h,r,g) groups={len(rows):,}")
    print(f"  context match methods={dict(match_cnt)}")

    # Shard evenly across n_shards
    per = math.ceil(len(rows) / n_shards)
    for si in range(n_shards):
        chunk = rows[si * per : (si + 1) * per]
        shard_dir = OUT_ROOT / f"{shard_prefix}_{si + 1:02d}"
        shard_dir.mkdir(parents=True, exist_ok=True)
        in_path = shard_dir / "input.jsonl"
        in_path.write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in chunk) + "\n",
            encoding="utf-8",
        )
        prompt_path = shard_dir / "prompt.txt"
        prompt_path.write_text(make_prompt(src, len(chunk), md_path, shard_dir), encoding="utf-8")
        print(f"  wrote {shard_dir.name}: {len(chunk)} groups")


def main() -> None:
    if OUT_ROOT.exists():
        shutil.rmtree(OUT_ROOT)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    extract_dict(
        src="rey1926",
        bundle_path=REPO / "data" / "rey1926" / "rey1926.json.gz",
        sub_path=REPO / "_work" / "v4_final" / "subentries.jsonl",
        hw_path=REPO / "_work" / "v4_final" / "headwords.jsonl",
        md_path=REY_MD,
        n_shards=10,
        shard_prefix="rey",
    )
    extract_dict(
        src="maciver1926",
        bundle_path=REPO / "_work" / "maciver_v3_pre" / "maciver1926.json.gz",
        sub_path=REPO / "_work" / "maciver_v3_pre" / "subentries.jsonl",
        hw_path=REPO / "_work" / "maciver_v3_pre" / "headwords.jsonl",
        md_path=MAC_MD,
        n_shards=5,
        shard_prefix="mac",
    )


if __name__ == "__main__":
    main()
