#!/usr/bin/env python3
"""Layer 3B: Direct async DeepSeek API proofreader for low-frequency Hanzi OCR mismatches
and suspicious single-char headwords in MacIver (1926)《客英大辭典》.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
import time
import urllib.request
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import translate_rey1926 as tr  # noqa: E402

SESSION_ID = str(uuid.uuid4())

LOWFREQ_PROMPT = """你是一位精通 1926 年紀多納《客英大辭典》（A Chinese-English Dictionary: Hakka-Dialect，嘉應州客家話）與早期鉛印繁體字 OCR 誤差的頂尖文獻校勘專家。
你將收到一批經「音字互證」檢出的疑難詞條，每條含：
- `key`：條目唯一鍵
- `h`：目前 OCR 出的漢字詞串
- `r`：原書 MacIver 羅馬字注音
- `hpp`：對應擴展客拼（H++）
- `g`：原書英文釋義
- `suspects`：音節對不上字音表的疑點位置（`pos`, `ch`, `syl`, `cands`）

【極端保守原則——寧漏勿誤】
1. **只有同時滿足以下 3 個條件**，才設 `"action": "fix"` 且 `"confidence": "high"`：
   - 該疑點漢字明顯是原書繁體鉛字形近／OCR 錯認（例如：`鬼崇→鬼祟`、`誘感→誘惑`、`塞漏竈→塞漏窿`、`兵器→兵品`反向、`機品→機器`、`打鵓鴣→打鷓鴣`、`奴才→...`）；
   - 改後的字在 **客語讀音（`hpp`）** 上吻合原書標音（多數可在 `cands` 找到）；
   - 改後的詞在 **語義（英文 `g`）** 上完全對應。
2. **絕對保留 1926 年真實客語用字／異體字／歷史寫法**：切勿把 `𠊎`、`噲`、`裡`、`帛`、`麼`、`咁`、`別`、`佢`、`唔`、`係`、`吂`、`兜`、`仔`、`着`、`倒`、`堦`、`粮`、`脱`、`脚`、`爲`、`衆`、`敎` 改寫成現代寫法。
3. 若是 **原書羅馬字 `r` / `hpp` OCR 誤認**（例如 `好 hàn` 實為 `háu`、`無 màn` 實為 `màu`、`錢 tshiêu` 實為 `tshiên`、`花 fu` 實為 `fa`、`後 hèn` 實為 `hèu`、`案 ò` 實為 `òn`、`忽 fu` 實為 `fut`），**漢字本身是對的，必須設 `"action": "keep"`**！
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
      "reason": "<15 字以內簡短說明，如 竈→窿(lung3, stop leak)>"
    }
  ]
}
```
務必返回與輸入等長且 `key` 完全一致的 `items`。"""

HW_SUSPECT_PROMPT = """你是一位精通 1926 年紀多納《客英大辭典》（嘉應州客家話）的單字字頭 OCR 校勘專家。
你將收到一批「單字字頭的讀音與目前漢字字音表完全不吻合」的疑難條目，每條含：
- `key`：條目唯一鍵
- `h`：目前 OCR 出的單字（可能已被形近誤認！）
- `r`：原書 MacIver 羅馬字注音（可信度極高，因排在該音節區！）
- `hpp`：對應擴展客拼（H++）
- `g`：原書英文釋義
- `p`：原書頁碼
- `cands`：該音節在客語字音表中的同音候選字（如未列出也可能有其他正字）

【極端保守原則——寧漏勿誤】
1. 只有當你能 **100% 確信** `h` 是某個**形近鉛印繁體字**的 OCR 誤認（例如：`鴨 Ap "To be disrespectful to." → 狎`、`狎 Ap "A duck." → 鴨`、`御 Hâm "To carry in the mouth" → 銜`、`毒 Ai "Given up to lust." → 毐`、`侯 Sù "Wait for." → 俟`、`侗 Thit "Unrestrained; free" → 倜`、`弧 Phû "A gourd; a calabash." → 瓠`、`不 Tún "A mound; a block." → 墩/𡉕` 等不確定的用 low），且改後的單字**同時**在字形、客語讀音（`r`/`hpp`）及英文釋義（`g`）上完全吻合，才設 `"action": "fix"` 且 `"confidence": "high"`。
2. 若原字可能是合法的客家話方言音、罕見古字讀音、或音節自身是 OCR 誤認（如 `錢 Tshiêu`、`違 Vâi`、`忽 Fu`、`報 Pàu`），或你無法 100% 確定唯一正字，一律設 `"action": "keep"` 或 `"confidence": "low"`！

【輸出格式】
只輸出合法 JSON：
```json
{
  "items": [
    {
      "key": "<與輸入相同>",
      "action": "fix",
      "new_h": "<單一繁體正字，keep 時填 null>",
      "confidence": "high",
      "reason": "<簡短說明>"
    }
  ]
}
```"""


def _call_sync(base_url: str, api_key: str, model: str, eff: str | None, sys_prompt: str, payload: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": "請逐條審校以下疑點條目，嚴格按 JSON 回傳：\n" + json.dumps({"items": payload}, ensure_ascii=False)},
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
            "User-Agent": "HakkaHistoricalDicts-MacOCRProofread/0.1",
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


async def async_main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("lowfreq", "hw"), default="lowfreq")
    ap.add_argument("--queue", type=Path, required=True)
    ap.add_argument("--out-jsonl", type=Path, required=True)
    ap.add_argument("--batch-size", type=int, default=20)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--base-url", default=tr.DEFAULT_BASE_URL)
    args = ap.parse_args()

    api_key = tr.load_api_key()
    eff = None if args.reasoning_effort.lower() == "none" else args.reasoning_effort
    sys_prompt = LOWFREQ_PROMPT if args.mode == "lowfreq" else HW_SUSPECT_PROMPT

    done_keys: set[str] = set()
    if args.out_jsonl.exists():
        for ln in args.out_jsonl.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                done_keys.add(str(json.loads(ln)["key"]))
            except Exception:
                pass

    raw_items = [json.loads(l) for l in args.queue.read_text(encoding="utf-8").splitlines() if l.strip()]
    todo = [r for r in raw_items if str(r["key"]) not in done_keys]
    print(f"[{args.mode}] Total={len(raw_items):,}, done={len(done_keys):,}, todo={len(todo):,}", flush=True)
    if not todo:
        return

    batches = [todo[i : i + args.batch_size] for i in range(0, len(todo), args.batch_size)]
    sem = asyncio.Semaphore(args.concurrency)
    args.out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    cnt: Counter[str] = Counter()
    t0 = time.time()

    async def do_batch(bi: int, b: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
        if args.mode == "lowfreq":
            payload = [
                {
                    "key": r["key"],
                    "h": r["h"],
                    "r": r["r"],
                    "hpp": r["hpp"],
                    "g": r["g"][:180],
                    "suspects": r.get("bad_pos") or r.get("suspects") or [],
                }
                for r in b
            ]
        else:
            payload = [
                {
                    "key": r["key"],
                    "h": r["h"],
                    "r": r["r"],
                    "hpp": r["hpp"],
                    "g": r["g"][:180],
                    "p": r.get("book_page"),
                    "cands": r.get("cands") or [],
                }
                for r in b
            ]
        async with sem:
            for att in range(1, 5):
                try:
                    parsed, _ = await asyncio.to_thread(_call_sync, args.base_url, api_key, args.model, eff, sys_prompt, payload)
                    by_k = {str(o["key"]): o for o in (parsed.get("items") or []) if isinstance(o, dict) and "key" in o}
                    out = [by_k[str(r["key"])] for r in b if str(r["key"]) in by_k]
                    return bi, out
                except Exception as exc:
                    if att >= 4:
                        print(f"[WARN] batch {bi}/{len(batches)} failed: {str(exc)[:120]}", flush=True)
                    await asyncio.sleep(min(30.0, 2.0 ** att + random.uniform(0.2, 1.0)))
            return bi, []

    written = 0
    with args.out_jsonl.open("a", encoding="utf-8") as fout:
        tasks = [asyncio.create_task(do_batch(i + 1, b)) for i, b in enumerate(batches)]
        for fut in asyncio.as_completed(tasks):
            bi, rows = await fut
            for r in rows:
                fout.write(json.dumps(r, ensure_ascii=False) + "\n")
                cnt[f"{r.get('action')}:{r.get('confidence')}"] += 1
                written += 1
            fout.flush()
            if bi % 10 == 0 or bi == len(batches):
                print(f"[{args.mode}] {bi}/{len(batches)} written={written}/{len(todo)} elapsed={time.time()-t0:.1f}s {dict(cnt)}", flush=True)
    print(f"[DONE {args.mode}] written={written}/{len(todo)} {dict(cnt)}", flush=True)


if __name__ == "__main__":
    asyncio.run(async_main())
