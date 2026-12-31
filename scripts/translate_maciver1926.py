#!/usr/bin/env python3
"""Async batch translator for D. MacIver (1926) `maciver1926.json.gz` -> Traditional Chinese.

Reuses the proven async engine, quota fail-fast, hot-reload, single-entry fallback,
and item-level `dmg` merge logic from `translate_rey1926.py`.
Zero external dependencies (stdlib only).
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import translate_rey1926 as tr  # noqa: E402

DEFAULT_INPUT = Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver_final/maciver1926.json.gz")
DEFAULT_OUT = Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/maciver1926_zh.jsonl")

MACIVER_SYSTEM_PROMPT = """你是一位精通 19 世紀末至 20 世紀初英國漢學、客家方言學與辭書編纂的頂尖學者。
你的任務是將紀多納（D. MacIver, 1926，M. C. MacKenzie 增訂）《客英大辭典》（A Chinese-English Dictionary: Hakka-Dialect，嘉應州客家話）的英文原文釋義與例詞／例句，準確翻譯為簡練、雅正、去翻譯腔的**繁體中文辭書語體**。

【核心原則——嚴禁腦補】
1. 必須聯合參考每條的漢字詞頭（id / h）、擴展客拼（hpp）與原書英文（g）來精準消歧。
2. **絕對忠實於 1926 原書已寫出的義項與語氣**：嚴禁根據現代普通話或現代客語常識，自行補充原書未錄的義項！
   - 例如：原書僅寫 `"To dream. A dream."` 時，只能譯「做夢。夢。」，不可擅自擴寫。
   - 原書寫 `"to strangle."` 時，只能譯「勒死；絞死。」或「縊死。」，不可自行補出未寫之義。
3. 原書若附有簡短英文說明、語境註釋或交叉參見（如 `Same as the last.`、`Also Yit.`、`Also read Sit.`、`Radical 177.`、`which see.`），須完整忠實譯出：
   - `Same as the last.` → `同上。`
   - `Also Yit.` / `Also read Sit.` → `另讀 Yit。` / `另讀 Sit。`
   - `Radical 177.` → `部首第 177。`
   - `which see.` → `詳見該條。`
4. **保留原書方言縮寫標註**（依 MacIver 導論 p. vii 第 70 行，不漏譯、不亂改）：
   - `(K.)` → `（嘉應）`、`K.` → `嘉應`（Ka-yin-chu 嘉應州）
   - `(F.)` → `（惠州）`、`F.` → `惠州`（Fui-chu-fu 惠州府）
   - `(C.)` → `（潮州）`、`C.` → `潮州`（Ch'au-chu-fu 潮州府）
5. **嚴格區分輕微 OCR 錯字與嚴重殘缺**：
   - 遇到輕微 OCR 錯字、殘餘斷行連字號（如 `for-give`、`con-demn`）、輕微括號異常，請結合詞頭與英文語境合理容錯翻譯，`damaged` 保持 `false`。
   - 若英文釋義開頭混入零碎的漢字、`|`、`丨` 或羅馬字碎片（非正文釋義部分），直接忽略開頭碎片，只翻譯英文釋義本身。
   - **僅在原文嚴重殘缺、完全無法判斷原意時**，譯文寫 `（原文殘缺，無法辨識。）`（若有可辨部分則保留可辨部分），**同時必須將該義項的 `damaged` 設為 `true`**！切勿在寫出「無法辨識」或「原文殘缺」時卻標為 `false`。
6. **嚴格正體繁體中文**：全文必須嚴格使用正體繁體中文（如「為、這、說、們、過、會、書、時、見、還、對、經、長、問、從、開、門、車、馬、魚、鳥、銅、鐵、編、紡、籠、針、熟、第、頓、穀、壓、發、鬱」等），切勿混入任何簡體字！

【辭書語體與縮略語規範】
- 語體：簡明書面繁體中文，去英文腔。
  - `to ...` → 直接以動詞起句，不加冗餘「去……」
  - `a ...` / `the ...` → 視語境簡潔表達，不濫用「一個／這一個」
  - 近義詞以「、」或「，」分隔；不同義項以「；」或「。」分隔。
  - `lit.` → `【直譯】`；`fig.` → `【喻】`；`coll.` / `colloq.` → `【口】`；`e.g.` → `例如`；`i.e.` → `即`；`etc.` → `等`。
  - `do.`（萬一仍殘留）→ `同上`。

【1926 漢學與教會專名術語表】
- `cash`（貨幣語境）→ `銅錢／制錢`
- `tael` → `銀兩／兩`
- `catty` → `斤`
- `picul` → `擔`
- `mace` → `錢（重量／銀兩單位）`
- `candareen` → `分（重量／銀兩單位）`
- `yamen` / `yamên` → `衙門`
- `mandarin` → `官員／官吏`
- `cangue` → `枷（刑具）`
- `bonze` → `和尚／僧人`
- `pagoda` → `佛塔／寶塔`（廟宇語境譯「寺廟」）
- `coolie` → `苦力／挑夫`
- `kotow` → `叩頭／磕頭`
- `congee` → `粥`
- `classifier` → `量詞`
- `diminutive` → `詞尾小稱`
- `Hanlin` → `翰林`
- `Imperial Academy` → `翰林院`
- `Peking Gazette` → `京報`
- `Mencius` / `Confucius` → `孟子` / `孔子`
- `Amida Buddha` → `阿彌陀佛`
- `Plantago major` → `車前草`

【輸出格式】
只輸出合法 JSON 物件，結構必須與輸入逐條、逐義項、逐例句嚴格等長對齊：
```json
{
  "items": [
    {
      "id": "<與輸入相同的 id>",
      "senses": [
        {
          "si": 0,
          "gZh": "<繁體中文釋義>",
          "damaged": false,
          "exZh": ["<與輸入 ex 等長的譯文陣列，無 ex 則省略或 []>"]
        }
      ]
    }
  ]
}
```
務必保證：`items` 的數量與 `id` 順序、每個 `senses` 的 `si`、`exZh` 的長度均與輸入完全一致。

【譯法範例】
輸入：`發` (`fad7`): `"To issue forth, put forth, to manifest."` ex: `打發人` `"to send one on an errand."`, `發粮` `"disburse salaries; give out rations."`
輸出：`gZh`: `"發出，吐出，顯現。"`，`exZh`: `["差遣人辦事。", "發放薪俸；發給口糧。"]`

輸入：`縊` (`ai1 / id7`): `"To hang, strangle. Also Yit."` ex: `縊死` `"to strangle."`, `自縊` `"to hang oneself."`
輸出：`gZh`: `"懸掛，縊死，絞死。另讀 Yit。"`，`exZh`: `["絞死；縊死。", "自縊；上吊。"]`

輸入：`革` (`gag7 / ged7`): `"Skins. (Radical 177.) To strip, cut off. Also Ket."`
輸出：`gZh`: `"獸皮，皮革。（部首第 177。）剝除，革去。另讀 Ket。"`
"""

EN_RESIDUAL_RE = re.compile(
    r"\b(?:with|from|that|this|have|been|were|they|their|which|when|where|what|"
    r"because|between|without|against|through|before|after|under|about|into|"
    r"someone|something|anything|nothing|person|people|house|water|money|goods|"
    r"small|large|great|short|long|very|much|many|more|most|some|such|than|"
    r"make|made|take|give|come|keep|hold|turn|bring|call|used|said|also)\b",
    re.I,
)

# Check Traditional Chinese strictness (reuse simplified char detector from translate_rey1926)
SANITY_TITLES = [
    "發", "夢", "頭", "定", "塞", "潮", "林", "革", "阿", "矮",
    "縊", "縊死", "自縊", "鴉片", "發財", "頭毛", "林下財主", "塞漏窿", "矮子", "唔知",
]


def run_mac_qa(entries: dict[str, list[dict[str, Any]]], results: dict[str, dict[str, Any]], report_path: Path | None) -> dict[str, Any]:
    simp_chars = getattr(tr, "SIMP_CHECK_CHARS", None)
    # Build simplified detector dynamically if translate_rey1926 keeps it local
    simp_re = re.compile(
        r"[为这说们过会书时见还对经长问从开车马鱼鸟铜铁编纺笼针熟顿压发郁国学体实关来点样儿进电东门专业两严丰临义乐习乡买乱争亏亚产亩享亲仅优伙传伤伦伪体余侧侦侨倾储催克免党兰兴养兽内决况冻净凉减凝创别利刷剂剑剧劝务动劳势勋匀医华协单卖卫厂厅历厉发变叙叠叶号叹吃各合吊同后吗吨听启吴员呜呢味呵周呼命和咒咬咱哀品哄响哑哗哪哭哲唤售唯唱商啊啃啦喂善喊喜喝喧喻喪]"
    )
    # Strict subset of unmistakable simplified-only glyphs (never valid Traditional)
    strict_simp = re.compile(
        r"[为这说们过会书时见还对经长问从开车马鱼鸟铜铁编纺笼针压郁国学体实关来点样儿进电东门专业两严丰临义乐习乡买乱争亏亚产亩亲仅优传伤伦伪侧侦侨倾储党兰兴养兽创剧劝务动劳势勋医华协单卖卫厂厅历厉变叶号叹启吴员呜哗哑响]"
    )

    stats = Counter()
    bad_simp: list[str] = []
    bad_en: list[str] = []
    bad_pipe: list[str] = []
    susp_len: list[str] = []
    samples: list[str] = []

    for title, slist in entries.items():
        rec = results.get(title)
        if not rec or len(rec.get("senses") or []) != len(slist):
            stats["missing_entries"] += 1
            continue
        stats["ok_entries"] += 1
        for si, (ss, gs) in enumerate(zip(slist, rec["senses"])):
            g_en = str(ss.get("g", ""))
            g_zh = str(gs.get("gZh", "")).strip()
            if not g_zh:
                stats["empty_gzh"] += 1
            if strict_simp.search(g_zh):
                stats["simp_bad"] += 1
                if len(bad_simp) < 15:
                    bad_simp.append(f"{title}[{si}]: {g_zh[:80]}")
            # Allow `Also read X` / `(C.)` / `(K.)` / `(F.)` / botanical Latin names
            g_zh_clean = re.sub(r"另讀\s+[A-Za-zÀ-ÿ]+", "", g_zh)
            if len(EN_RESIDUAL_RE.findall(g_zh_clean)) >= 2:
                stats["residual_en"] += 1
                if len(bad_en) < 15:
                    bad_en.append(f"{title}[{si}]: {g_zh[:80]}")
            if "|" in g_zh or "丨" in g_zh:
                stats["pipe_hits"] += 1
                if len(bad_pipe) < 10:
                    bad_pipe.append(f"{title}[{si}]: {g_zh[:80]}")
            if len(g_en) >= 35 and len(g_zh) <= 2 and "同上" not in g_zh:
                stats["suspicious_length"] += 1
                if len(susp_len) < 10:
                    susp_len.append(f"{title}[{si}]: EN={g_en[:50]} -> ZH={g_zh}")

            in_ex = ss.get("ex") or []
            got_ex = gs.get("exZh") or []
            if len(in_ex) != len(got_ex):
                stats["ex_len_mismatch"] += 1
            for ei, (eo, ez_raw) in enumerate(zip(in_ex, got_ex)):
                ez = str(ez_raw).strip()
                if not ez:
                    stats["empty_exzh"] += 1
                if strict_simp.search(ez):
                    stats["simp_bad"] += 1
                    if len(bad_simp) < 15:
                        bad_simp.append(f"{title}[{si}].ex[{ei}]: {ez[:80]}")
                if len(EN_RESIDUAL_RE.findall(ez)) >= 2:
                    stats["residual_en"] += 1
                    if len(bad_en) < 15:
                        bad_en.append(f"{title}[{si}].ex[{ei}]: {ez[:80]}")
                if "|" in ez or "丨" in ez:
                    stats["pipe_hits"] += 1

            if title in SANITY_TITLES and si == 0:
                ex_prev = "; ".join(f"{e['h']}={z}" for e, z in list(zip(in_ex, got_ex))[:3])
                samples.append(f"- **{title}** (`{ss.get('hpp','')}`): `{g_en[:90]}` → **{g_zh}**" + (f" ｜例：{ex_prev}" if ex_prev else ""))

    lines = [
        "# MacIver (1926)《客英大辭典》En → 繁體中文 QA 報告",
        "",
        f"- 統計：`{dict(stats)}`",
        "",
        "## 抽樣對照",
        *samples,
    ]
    if bad_simp:
        lines += ["", "## 簡體字命中", *[f"- {x}" for x in bad_simp]]
    if bad_en:
        lines += ["", "## 英文殘留命中", *[f"- {x}" for x in bad_en]]
    if bad_pipe:
        lines += ["", "## 豎線殘留命中", *[f"- {x}" for x in bad_pipe]]
    if susp_len:
        lines += ["", "## 異常短譯", *[f"- {x}" for x in susp_len]]

    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dict(stats)


async def async_main() -> None:
    # Override translate_rey1926 system prompt to MacIver English -> Zh-Hant prompt!
    tr.SYSTEM_PROMPT = MACIVER_SYSTEM_PROMPT

    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--out-jsonl", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--report-md", type=Path, default=None)
    ap.add_argument("--sanity", action="store_true", help="Run 20-entry sanity check")
    ap.add_argument("--full", action="store_true", help="Translate all entries (resumable)")
    ap.add_argument("--qa-only", action="store_true")
    ap.add_argument("--retranslate-ids", default="")
    ap.add_argument("--retranslate-file", type=Path, default=None)
    ap.add_argument("--merge-bundle", type=Path, default=None)
    ap.add_argument("--merge-only", action="store_true")
    ap.add_argument("--version-bump", default="0.1.0")
    ap.add_argument("--char-batch-size", type=int, default=8)
    ap.add_argument("--word-batch-size", type=int, default=25)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--base-url", default=tr.DEFAULT_BASE_URL)
    args = ap.parse_args()

    if args.merge_only:
        if not args.merge_bundle:
            raise SystemExit("--merge-only requires --merge-bundle <path>")
        stats = tr.merge_into_bundle(args.input, args.out_jsonl, args.merge_bundle, version_bump=args.version_bump)
        print("=== MERGE SUMMARY ===")
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return

    bundle = json.loads(gzip.decompress(args.input.read_bytes()).decode("utf-8"))
    entries: dict[str, list[dict[str, Any]]] = bundle["entries"]

    if args.sanity:
        selected = [(t, "sanity") for t in SANITY_TITLES if t in entries]
        include_stratum = True
    elif args.full:
        selected = [(t, "char" if len(t) == 1 else "word") for t in entries]
        include_stratum = False
    else:
        selected = [(t, "sanity") for t in SANITY_TITLES if t in entries]
        include_stratum = True

    retranslate_set = {x.strip() for x in args.retranslate_ids.split(",") if x.strip()}
    if args.retranslate_file and args.retranslate_file.exists():
        for ln in args.retranslate_file.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                retranslate_set.add(ln.strip())

    args.out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    results = tr.load_jsonl_results(args.out_jsonl)
    todo = [(t, s) for t, s in selected if (t not in results or t in retranslate_set)]
    print(f"Selected {len(selected):,}; cached {len(results):,}; todo {len(todo):,}", flush=True)

    totals = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}
    run_stats = {"retries": 0, "hits_429": 0, "fallbacks": 0, "failed_entries": 0}
    eff = None if args.reasoning_effort.lower() == "none" else args.reasoning_effort
    abort_event = asyncio.Event()
    t_start = time.monotonic()

    if todo and not args.qa_only:
        key_box = [tr.load_api_key()]
        err_counter = [0]
        batches = tr.make_batches(todo, entries, args.char_batch_size, args.word_batch_size)
        print(f"Scheduled {len(batches):,} batches, concurrency={args.concurrency}, reasoning_effort={eff}", flush=True)
        sem = asyncio.Semaphore(args.concurrency)
        verbose = len(batches) <= 10
        tasks = [
            asyncio.create_task(
                tr.process_batch(
                    sem, bi, len(batches), b, entries, args.base_url, key_box,
                    args.model, eff, include_stratum, verbose, abort_event, err_counter,
                )
            )
            for bi, b in enumerate(batches)
        ]
        done_b = 0
        done_e = 0
        last_log = t_start
        with args.out_jsonl.open("a", encoding="utf-8") as fout:
            for fut in asyncio.as_completed(tasks):
                rows, usage, st, _errs = await fut
                done_b += 1
                done_e += len(rows)
                tr._add_usage(totals, usage)
                for k in run_stats:
                    run_stats[k] += st[k]
                for r in rows:
                    results[str(r["id"])] = r
                    fout.write(json.dumps(r, ensure_ascii=False) + "\n")
                fout.flush()
                now = time.monotonic()
                if not verbose and (done_b == 1 or done_b % 10 == 0 or (now - last_log) >= 30.0 or done_b == len(batches)):
                    last_log = now
                    el = now - t_start
                    eta = (len(batches) - done_b) / max(1e-6, done_b / max(0.001, el)) / 60.0
                    print(
                        f"[progress {done_b}/{len(batches)} ({100*done_b/len(batches):.1f}%)] "
                        f"entries={done_e:,}/{len(todo):,} elapsed={el/60:.1f}m eta={eta:.1f}m "
                        f"tok_in={totals['prompt_tokens']:,}(cached {totals['cached_tokens']:,}) "
                        f"tok_out={totals['completion_tokens']:,} "
                        f"retries={run_stats['retries']} 429={run_stats['hits_429']} "
                        f"fb={run_stats['fallbacks']} fail={run_stats['failed_entries']}",
                        flush=True,
                    )

    if abort_event.is_set():
        print(f"[ABORTED] Fatal quota/auth error; saved {len(results):,}/{len(selected):,}", flush=True)
        sys.exit(2)

    if retranslate_set:
        tr.rewrite_dedup_jsonl(args.out_jsonl, results, list(entries.keys()))

    qa_entries = {t: entries[t] for t, _ in selected} if args.sanity else entries
    qa = run_mac_qa(qa_entries, results, args.report_md)
    print("=== QA SUMMARY ===", json.dumps(qa, ensure_ascii=False), flush=True)
    if args.merge_bundle and not args.sanity:
        mstats = tr.merge_into_bundle(args.input, args.out_jsonl, args.merge_bundle, version_bump=args.version_bump)
        print("=== MERGE SUMMARY ===", json.dumps(mstats, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    asyncio.run(async_main())
