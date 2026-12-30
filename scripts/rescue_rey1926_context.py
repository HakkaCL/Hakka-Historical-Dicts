#!/usr/bin/env python3
"""Direct async DeepSeek API context-rescue worker for Rey (1926) OCR Markdown shards.

Automatically finds the exact matching line near `line` (+/- 60 lines), attaches the raw
surrounding Markdown lines (-2..+5 lines), and asks `opencode-go / deepseek-v4.1-flash`
to recover truncated/column-wrapped French glosses without inventing any unattested text.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import translate_rey1926 as tr  # noqa: E402

SESSION_ID = str(uuid.uuid4())
DEFAULT_MD = Path("/Users/trenton/Projects/Hagngi-Data/sources/pdf/Dictionnaire Chinois-Francais dialecte Hac-ka 客法大辭典.雷卻利.1926.md")

SYSTEM_PROMPT = """你是雷卻利（Ch. Rey, 1926）《客法大辭典》OCR 文獻搶救專家。
你將收到一組待搶救條目，每條均已附上原始 OCR Markdown 中最相關的數行原文（帶行號 `[L12345]`）。

【鐵律——嚴禁腦補】
1. 只能從該條附帶的 `context` 原文中找回被換行／分欄切斷的法語釋義（例如 `dix pieds car-` + 下一行 `rés.` → `dix pieds carrés.`；未閉合的 `(Voir ...)` / `(V. ...)` / `(plus vulgairement ...)`；跨行截斷的 `bou-` + `[teille.`），或修正明顯的 `new_h` / `new_r` 切分錯誤。
2. **絕對禁止編造 `context` 原文中未出現的任何法語單詞！** 如果 `context` 中確實沒有後續文字、或後續嚴重殘損無法拼回完整原意，設 `"status": "unrecoverable"`，`new_h`/`new_r`/`new_g` 均設 `null`。
3. 若檢查 `context` 後發現原本的 `g` 其實已完整正確，設 `"status": "already_ok"`。
4. `"evidence_lines"` 必須只填寫你實際引用的 `context` 行號整數陣列（如 `[44667, 44668]`）。

【輸出格式】
只輸出合法 JSON：
```json
{
  "items": [
    {
      "key": "<與輸入相同>",
      "status": "fixed",
      "new_h": "<無改動則填原 h，unrecoverable/already_ok 填 null>",
      "new_r": "<無改動則填原 r，unrecoverable/already_ok 填 null>",
      "new_g": "<完整恢復後的法語釋義，unrecoverable/already_ok 填 null>",
      "evidence_lines": [44667, 44668],
      "reason": "<簡短中文說明>"
    }
  ]
}
```"""


def find_context_lines(raw_lines: list[str], item: dict[str, Any]) -> list[str]:
    anchor = int(item.get("line") or 0)
    if anchor <= 0:
        return []
    n = len(raw_lines)
    lo = max(1, anchor - 20)
    hi = min(n, anchor + 55)
    h = str(item.get("h") or "")
    g = str(item.get("g") or "").strip()
    r = str(item.get("r") or "").strip()
    g_toks = [t for t in re.split(r"\s+", g.lower()) if len(t) >= 4][:3]
    r_toks = [t for t in re.split(r"\s+", r.lower()) if len(t) >= 2][:2]
    h_bigrams = [h[i : i + 2] for i in range(max(0, len(h) - 1))] if len(h) >= 2 else [h]

    best_ln = anchor
    best_score = -1
    for ln in range(lo, hi + 1):
        txt = raw_lines[ln - 1]
        tl = txt.lower()
        sc = 0
        if g and len(g) >= 6 and g[: min(16, len(g))].lower() in tl:
            sc += 50
        for gt in g_toks:
            if gt in tl:
                sc += 8
        for bg in h_bigrams:
            if bg and bg in txt:
                sc += 6
        for rt in r_toks:
            if rt in tl:
                sc += 3
        if sc > best_score:
            best_score = sc
            best_ln = ln

    c_lo = max(1, best_ln - 3)
    c_hi = min(n, best_ln + 6)
    return [f"[L{ln}] {raw_lines[ln - 1]}" for ln in range(c_lo, c_hi + 1)]


def _call_sync(base_url: str, api_key: str, model: str, eff: str | None, payload: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "請逐條核對原始 Markdown 上下文並輸出搶救結果 JSON：\n" + json.dumps({"items": payload}, ensure_ascii=False)},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
    }
    if eff:
        body["reasoning_effort"] = eff
    req = urllib.request.Request(
        base_url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "HakkaHistoricalDicts-Rescue/0.1",
            "x-opencode-session": SESSION_ID,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = data["choices"][0]["message"].get("content") or ""
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.S).strip()
    return json.loads(content), (data.get("usage") or {})


async def run_shard(in_path: Path, out_path: Path, raw_lines: list[str], api_key: str, model: str, eff: str | None, base_url: str, batch_size: int, concurrency: int) -> None:
    items = [json.loads(l) for l in in_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    enriched = [
        {
            "key": it["key"],
            "target_keys": it.get("target_keys") or [it["key"]],
            "h": it["h"],
            "r": it["r"],
            "g": it["g"],
            "reason": it.get("reason", ""),
            "context": find_context_lines(raw_lines, it),
        }
        for it in items
    ]
    batches = [enriched[i : i + batch_size] for i in range(0, len(enriched), batch_size)]
    sem = asyncio.Semaphore(concurrency)
    cnt: Counter[str] = Counter()

    async def do_batch(b: list[dict[str, Any]]) -> list[dict[str, Any]]:
        payload = [{k: x[k] for k in ("key", "h", "r", "g", "reason", "context")} for x in b]
        tk_map = {x["key"]: x["target_keys"] for x in b}
        async with sem:
            for att in range(1, 5):
                try:
                    parsed, _ = await asyncio.to_thread(_call_sync, base_url, api_key, model, eff, payload)
                    by_k = {str(o["key"]): o for o in (parsed.get("items") or []) if isinstance(o, dict) and "key" in o}
                    res = []
                    for x in b:
                        o = by_k.get(x["key"])
                        if o:
                            o["target_keys"] = tk_map[x["key"]]
                            res.append(o)
                    return res
                except Exception as exc:
                    if att >= 4:
                        print(f"[WARN] {in_path.parent.name} batch failed: {str(exc)[:120]}", flush=True)
                    await asyncio.sleep(min(30.0, 2.0 ** att + random.uniform(0.2, 1.0)))
            return []

    out_rows: list[dict[str, Any]] = []
    for fut in asyncio.as_completed([asyncio.create_task(do_batch(b)) for b in batches]):
        rs = await fut
        for r in rs:
            cnt[str(r.get("status"))] += 1
            out_rows.append(r)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fout:
        for r in out_rows:
            fout.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[DONE] {in_path.parent.name}: {len(out_rows)}/{len(items)} -> {dict(cnt)}", flush=True)


async def async_main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=DEFAULT_MD)
    ap.add_argument("--shard-dir", type=Path, action="append", required=True)
    ap.add_argument("--batch-size", type=int, default=10)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--base-url", default=tr.DEFAULT_BASE_URL)
    args = ap.parse_args()

    api_key = tr.load_api_key()
    raw_lines = args.md.read_text(encoding="utf-8").splitlines()
    eff = None if args.reasoning_effort.lower() == "none" else args.reasoning_effort
    for sd in args.shard_dir:
        await run_shard(sd / "input.jsonl", sd / "output.jsonl", raw_lines, api_key, args.model, eff, args.base_url, args.batch_size, args.concurrency)


if __name__ == "__main__":
    asyncio.run(async_main())
