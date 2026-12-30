#!/usr/bin/env python3
"""Layer 3B: Direct async DeepSeek API proofreader for low-frequency Hanzi OCR mismatches in Rey (1926)."""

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

SYSTEM_PROMPT = """你是一位精通 1926 年雷卻利《客法大辭典》（嘉應州客家話）與早期鉛印繁體字 OCR 誤差的頂尖文獻校勘專家。
你將收到一批經「音字互證」檢出的疑難詞條，每條含：
- `key`：條目唯一鍵
- `h`：目前 OCR 出的漢字詞串
- `r`：原書雷氏注音
- `hpp`：對應擴展客拼（H++）
- `g`：原書法語釋義
- `suspects`：音節對不上字音表的疑點位置（`pos`, `char`, `hpp`, `known`, `cands`）

【極端保守原則——寧漏勿誤】
1. **只有同時滿足以下 3 個條件**，才設 `"action": "fix"` 且 `"confidence": "high"`：
   - 該疑點漢字明顯是原書繁體鉛字形近／OCR 錯認（例如：`鬼崇→鬼祟`、`誘感→誘惑`、`攜子→賴子`、`椴→當`、`殼→夠`、`廷→延`、`孑→子`、`入→人`、`蟶→怪`、`打架→打交` 等）；
   - 改後的字在 **客語讀音（`hpp`）** 上吻合原書標音（多數可在 `cands` 找到）；
   - 改後的詞在 **語義（法語 `g`）** 上完全對應。
2. **絕對保留 1926 年真實客語用字／異體字／歷史寫法**：切勿把 `𠊎`、`噲`、`裡`、`帛`、`麼`、`咁`、`別`、`佢`、`唔`、`係`、`吂`、`兜`、`仔`、`着`、`倒` 改寫成現代普通話。
3. 若是 **原書羅馬字 `hpp` OCR 誤認**（漢字本身是對的，例如 `勉力 lud8`、`忠直 chud8`、`分身家 shun1`、`我少佢一吊錢 od8`），**必須設 `"action": "keep"`**！
4. 絕不增刪字數：`new_h` 的漢字數量必須與原 `h` 完全相等。
5. 不確定時一律設 `"action": "keep"` 或 `"confidence": "low"`。

【輸出格式】
只輸出合法 JSON：
```json
{
  "items": [
    {
      "key": "<與輸入相同>",
      "action": "fix",
      "new_h": "<修正後的完整 h，keep 時填 null>",
      "confidence": "high",
      "reason": "<15 字以內簡短說明，如 崇→祟(sui5, 鬼祟)>"
    }
  ]
}
```
務必返回與輸入等長且 `key` 完全一致的 `items`。"""


def _call_sync(base_url: str, api_key: str, model: str, eff: str | None, batch: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = [
        {
            "key": r["key"],
            "h": r["h"],
            "r": r["r"],
            "hpp": r["hpp"],
            "g": r["g"][:180],
            "suspects": r["suspects"],
        }
        for r in batch
    ]
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "請逐條審校以下疑點詞條，嚴格按 JSON 回傳：\n" + json.dumps({"items": payload}, ensure_ascii=False)},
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
            "User-Agent": "HakkaHistoricalDicts-OCRProofread/0.1",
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


async def process_batch(
    sem: asyncio.Semaphore,
    bidx: int,
    total: int,
    batch: list[dict[str, Any]],
    api_key: str,
    model: str,
    eff: str | None,
    base_url: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    async with sem:
        for att in range(1, 5):
            try:
                parsed, usage = await asyncio.to_thread(_call_sync, base_url, api_key, model, eff, batch)
                items = parsed.get("items") or []
                by_key = {str(it["key"]): it for it in items if isinstance(it, dict) and "key" in it}
                out_rows: list[dict[str, Any]] = []
                for r in batch:
                    it = by_key.get(r["key"])
                    if it:
                        out_rows.append({
                            "key": r["key"],
                            "old_h": r["h"],
                            "hpp": r["hpp"],
                            "g": r["g"][:120],
                            "action": str(it.get("action") or "keep"),
                            "new_h": it.get("new_h"),
                            "confidence": str(it.get("confidence") or "low"),
                            "reason": str(it.get("reason") or ""),
                        })
                return out_rows, {
                    "in": int(usage.get("prompt_tokens") or 0),
                    "out": int(usage.get("completion_tokens") or 0),
                    "cached": int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
                }
            except urllib.error.HTTPError as exc:
                err_b = exc.read().decode("utf-8", errors="replace")[:200]
                if exc.code in (401, 402, 403):
                    print(f"[FATAL] HTTP {exc.code}: {err_b}", flush=True)
                    raise SystemExit(2)
                await asyncio.sleep(min(40.0, 2.0 ** att + random.uniform(0.2, 1.0)))
            except Exception as exc:
                if att >= 4:
                    print(f"[WARN] batch {bidx+1}/{total} failed: {str(exc)[:140]}", flush=True)
                await asyncio.sleep(1.5 * att + random.uniform(0.2, 0.8))
        return [], {"in": 0, "out": 0, "cached": 0}


async def async_main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/audit_lowfreq_ocr.jsonl"))
    ap.add_argument("--out-jsonl", type=Path, default=Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/lowfreq_ocr_verdicts.jsonl"))
    ap.add_argument("--batch-size", type=int, default=20)
    ap.add_argument("--concurrency", type=int, default=12)
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--base-url", default=tr.DEFAULT_BASE_URL)
    args = ap.parse_args()

    api_key = tr.load_api_key()
    all_rows = [json.loads(l) for l in args.queue.read_text(encoding="utf-8").splitlines() if l.strip()]
    done: dict[str, dict[str, Any]] = {}
    if args.out_jsonl.exists():
        for l in args.out_jsonl.read_text(encoding="utf-8").splitlines():
            if not l.strip():
                continue
            try:
                o = json.loads(l)
                done[str(o["key"])] = o
            except json.JSONDecodeError:
                pass
    todo = [r for r in all_rows if r["key"] not in done]
    print(f"Low-freq OCR proofread: total={len(all_rows):,} cached={len(done):,} todo={len(todo):,}", flush=True)
    if not todo:
        return

    batches = [todo[i : i + args.batch_size] for i in range(0, len(todo), args.batch_size)]
    sem = asyncio.Semaphore(args.concurrency)
    eff = None if args.reasoning_effort.lower() == "none" else args.reasoning_effort
    t0 = time.monotonic()
    totals = {"in": 0, "out": 0, "cached": 0}
    act_cnt: Counter[str] = Counter()
    tasks = [asyncio.create_task(process_batch(sem, i, len(batches), b, api_key, args.model, eff, args.base_url)) for i, b in enumerate(batches)]
    done_b = 0
    with args.out_jsonl.open("a", encoding="utf-8") as fout:
        for fut in asyncio.as_completed(tasks):
            rows, u = await fut
            done_b += 1
            for k in totals:
                totals[k] += u[k]
            for r in rows:
                done[r["key"]] = r
                act_cnt[f"{r['action']}:{r['confidence']}"] += 1
                fout.write(json.dumps(r, ensure_ascii=False) + "\n")
            fout.flush()
            if done_b == 1 or done_b % 15 == 0 or done_b == len(batches):
                el = time.monotonic() - t0
                print(
                    f"[ocr-proof {done_b}/{len(batches)} ({100*done_b/len(batches):.1f}%)] "
                    f"elapsed={el/60:.1f}m tok_in={totals['in']:,}(cached {totals['cached']:,}) "
                    f"tok_out={totals['out']:,} verdicts={dict(act_cnt)}",
                    flush=True,
                )
    print(f"DONE: {len(done):,}/{len(all_rows):,} verdicts saved to {args.out_jsonl}", flush=True)


if __name__ == "__main__":
    asyncio.run(async_main())
