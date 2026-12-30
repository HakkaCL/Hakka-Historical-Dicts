#!/usr/bin/env python3
"""Async batch translator for Charles Rey (1926) `rey1926.json.gz` -> Traditional Chinese.

Uses OpenAI-compatible chat completions (`opencode-go / deepseek-v4.1-flash` by default)
reading `OPENCODE_GO_API_KEY` from the environment or `~/.dsh/.credentials.yaml`.
Zero external dependencies (stdlib only).
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

DEFAULT_INPUT = Path("/Users/trenton/Projects/Hakka-Historical-Dicts/data/rey1926/rey1926.json.gz")
DEFAULT_OUT = Path("/Users/trenton/Projects/Hakka-Historical-Dicts/_work/rey1926_zh.jsonl")
DEFAULT_BASE_URL = "https://opencode.ai/inference/go/openai/v1/chat/completions"
SESSION_ID = str(uuid.uuid4())

SYSTEM_PROMPT = """你是一位精通 19 世紀末至 20 世紀初法國漢學、客家方言學與辭書編纂的頂尖學者。
你的任務是將雷卻利（Ch. Rey, 1926）《客法大辭典》（嘉應州客家話）的法語原文釋義與例句，準確翻譯為簡練、雅正、去翻譯腔的**繁體中文辭書語體**。

【核心原則——嚴禁腦補】
1. 必須聯合參考每條的漢字詞頭（id / h）、擴展客拼（hpp）與原書法語（g）來精準消歧。
2. **絕對忠實於 1926 原書已寫出的義項與語氣**：嚴禁根據現代普通話或現代客語常識，自行補充原書未錄的義項！
   - 例如：原書僅寫 `rêver.` 時，只能譯「做夢。」，不可擅自擴寫為「做夢；空想；幻想。」
   - 原書寫 `un banc.` 時，只能譯「一條長凳。」，不可補「板凳；椅子」。
3. 原書若附有簡短法語解釋、使用語境、括號說明或詞頭交叉參見 `(V. Fâc.)`、`(V. k'eoú)`，須完整忠實譯出，詞頭參見統一寫作 `（參見 Fâc）`。
4. **忽略 OCR 殘留的開頭拼讀或漢字碎片**：若 `g` 欄位開頭混入零碎的原書羅馬字、數字、豎線或拆字碎片（例如 `5 gnîn ivrogne.`、`ké· t'í fōng le purgatoire...`、`| 洩 moúng siêt épanchement nocturne.`、`tà gnìn battre un homme.`、`⿱𠂟目 k’ón. Regarder...`、`tchoul tch'oùng kóng lím k'î sim il empêche...`），請直接忽略這些開頭碎片，僅翻譯其中的法語釋義本身。（但若法語句中以括號或說明語境主動引用讀音，則照常保留。）
5. **嚴格區分輕微 OCR 錯字與嚴重殘缺**：
   - 遇到輕微 OCR 錯字（如 `réver`、`il y á`、`même' en rêve`、`bèsser`、`g orguen`、`praole` 等），結合客語詞頭與語境合理容錯翻譯，`damaged` 保持 `false`。
   - **僅在原文（義項或例句）嚴重殘缺、完全無法判斷原意時**（例如 `bé: loúng com`），譯文寫 `（原文殘缺，無法辨識。）`（若有可辨部分則保留可辨部分），**同時必須將該義項的 `damaged` 設為 `true`**！切勿在寫出「無法辨識」或「原文殘缺」時卻標為 `false`。

【辭書語體與縮略語規範】
- 語體：簡明書面繁體中文，去法語腔。
  - `se dit de...` → `指……` / `謂……`
  - `qui...` / `celui qui...` → 視語境譯為 `……者` / `……的` / 直接作動詞或形容詞
  - 法語同組近義詞以「、」或「，」分隔；不同義項以「；」或「——」對應原文層次分隔。
  - 句尾標點與原書體例協調（完整句保留句號，短釋義保持簡潔）。
- 固定縮略語：
  - `fig.` → `【喻】`
  - `p. ext.` → `【引申】`
  - `litt.` → `【直譯】`
  - `id.` / `même sens` → `同上` / `同義`
  - `c.-à-d.` → `即`
  - `qqn` / `qqch` → `某人` / `某事（物）`
  - `(V. X)` / `(Voir X)` → `（參見 X）`（僅指字典詞頭交叉參見，非書目出處！）
- **【嚴禁在 `exZh` / `litExZh` 中重複輸出書目出處標籤】**：
  - 前端會獨立渲染每條例句／書證的 `c` 出處標籤，因此在 `exZh` 與 `litExZh` 內**不要輸出**句尾括號內的書目縮寫或其中譯書名，例如：`(V.S.)`、`(V. S.)`、`(Pr.)`、`(Pr:)`、`(I.J.)`、`(I. J.)`、`(V.J.)`、`(V. J.)`、`(Cat.)`、`(Div.)`、`(C.P.)`、`(D.C.)`、`(Rev.)`、`(H.S.)`、`(Ps. ...)`，以及 `（《聖人言行》）`、`（參見《聖人言行》）`、`（《要理問答》）`、`（《遵主聖範》）`、`（《耶穌言行》）`、`（《聖教日課》）`、`（《聖教雜誌》）`、`（Div.）` 等，一律略去，只保留正文譯文。
  - 若某條例句／書證的 `g` **僅含**書目標籤而無任何法語正文（例如 `"(7 V.)"`），請輸出 `（原文殘缺，無法辨識。）` 並將 `damaged` 設為 `true`，絕不可輸出空字串。
- **【嚴格正體繁體中文】**：全文必須嚴格使用正體繁體中文（例如「為、這、說、們、過、會、書、時、見、還、對、經、長、問、從、開、門、車、馬、魚、鳥、銅、鐵、編、紡、籠、針、熟、第、頓」等），切勿混入任何簡體字。

【1926 漢學與天主教專名術語表】
- `sapèque` → 銅錢／制錢
- `ligature` → 貫／吊（串錢）
- `taël` → 銀兩／兩
- `picul` → 擔
- `cangue` → 枷（刑具）
- `bonze` → 和尚／僧人
- `pagode` → 廟宇／寺廟
- `lettré` → 讀書人／士人
- `mandarin` → 官員／官吏
- `préfet` → 知府
- `sous-préfet` → 知縣
- `yamoun` → 衙門
- `acte de contrition` → 發痛悔（經）
- `contrition` → 痛悔
- `concile œcuménique` → 大公會議
- `grâce` → 聖寵（教會語境）／恩惠（世俗語境）
- `baptême` → 聖洗／洗禮
- `messe` → 彌撒
- `confession` → 告解
- `communion` → 領聖體／聖體
- `purgatoire` → 煉獄
- `enfer` → 地獄
- `paradis` / `ciel` → 天堂／天（視語境）
- `âme` → 靈魂
- `péché` → 罪過／罪
- `vertu` → 德行／超德
- `diable` / `démon` → 魔鬼
- `ange` → 天神／天使
- `Seigneur` / `Dieu` → 天主（教會語境）／神明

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
          "exZh": ["<與輸入 ex 等長的譯文陣列，無 ex 則省略或 []>"],
          "litExZh": ["<與輸入 litEx 等長的譯文陣列，無 litEx 則省略或 []>"]
        }
      ]
    }
  ]
}
```
務必保證：`items` 的數量與 `id` 順序、每個 `senses` 的 `si`、`exZh` 的長度、`litExZh` 的長度均與輸入完全一致。

【譯法範例】
輸入：
- `發` (`bod7`): `"Produire, naître, croître, devenir.—Eprouver un sentiment ou une impression."`
  ex: `發大水` `"il y á inondation."` / `個隻屋好發` `"cette famille est très riche."`
輸出：`gZh`: `"產生，出生，生長，變成。——產生某種情感或感受。"`，`exZh`: `["發大水；鬧水災。", "這戶人家很富裕。"]`

輸入：
- `塞` (`sed7`): `"Combler un fossé, boucher, obstruer."`
  ex: `塞溇一偶窮` `"bé: loúng com"`
  litEx: `阻塞主寵降臨其心` `"tchoul tch'oùng kóng lím k'î sim il empêche la grâce de Dieu de descendre en lui. (I. J.)"`
輸出：`gZh`: `"填塞溝壑，堵塞，阻塞。"`，`damaged`: `true`，`exZh`: `["（原文殘缺，無法辨識。）"]`，`litExZh`: `["他阻礙天主的聖寵降臨其心。"]`

輸入：
- `爛酒個人` (`lan5 ziu3 ge1`): `"5 gnîn ivrogne."`
輸出：`gZh`: `"酒鬼。"`

輸入：
- `發夢` (`fad7 mung5 / bod7 mung5`): `"réver, faire un songe."`
輸出：`gZh`: `"做夢，作夢。"`

輸入：
- `一張凳` (`id7 zhong1 den5`): `"un banc."`
輸出：`gZh`: `"一條長凳。"`

輸入：
- `唔使` (`m2 sii3`): `"la chose n'est pas nécessaire, c'est inutile, n'avoir pas besoin."`
輸出：`gZh`: `"不必要，無用，不需要。"`

輸入：
- `發痛悔` (`fad7 tung5 fi5`): `"faire un acte de contrition."`
輸出：`gZh`: `"發痛悔；行痛悔禮。"`
"""

ICONIC_CHARS = list("發夢頭懷食打走看講唔佢轉細好老水火心手人")
ICONIC_WORDS = [
    "發夢", "發虱嫣", "一張凳", "倒轉頭", "唔使", "打把勢", "發大水", "發人瘟",
    "頭哪", "頭哪殼", "打交", "食飯", "屋下", "佢兜", "𠊎兜", "轉屋下",
    "手指公", "細人仔", "阿公", "阿婆", "做麼個", "好勢", "唔知", "無用", "無要緊",
]
VERIFY_FIXES_TITLES = ["發", "落", "塞", "惜", "網", "懷", "發夢", "唔使", "爛酒個人", "苦個地方"]

SINOLOGY_RE = re.compile(
    r"sapèque|cangue|taël|picul|ligature|bonze|pagode|lettré|mandarin|préfet|yamoun|"
    r"contrition|concile|prêtre|messe|péché|enfer|paradis|âme|diable|baptême|purgatoire|"
    r"confession|communion|\bfig\.|\blitt\.|p\.\s*ext\.|\bqqn\b|c\.-à-d\.|\bid\.",
    re.I,
)

OCR_NOISE_RE = re.compile(
    r"réver|il y á|même'|\bg orguen|[^A-Za-zÀ-ÿ]'\s|\b[a-z]{1,2}\s+org|[σ§£¥~`^]|"
    r"[A-Za-zÀ-ÿ]\s*,\s*,|[a-zÀ-ÿ]-[\s]+[a-zÀ-ÿ]",
)

FR_RESIDUAL_RE = re.compile(
    r"\b(?:dans|avec|pour|sans|chez|entre|sous|après|avant|celui|celle|ceux|cette|"
    r"être|avoir|faire|aller|prendre|donner|venir|voir|dire|mettre|devenir|"
    r"quelque|chose|homme|femme|enfant|maison|grand|petit|mauvais|aussi|mais|donc|"
    r"quand|comme|leur|leurs|notre|votre|nous|vous|sont|est|une|des|les|par|sur)\b",
    re.I,
)

DAMAGED_META_RE = re.compile(
    r"無法辨識|無法翻譯|原文殘缺|字跡殘缺|原文缺損|（\s*殘缺\s*）|\[\s*殘缺\s*\]"
)

QUOTA_ERR_RE = re.compile(
    r"quota|usage.?limit|insufficient|credit|balance|billing|expired|unauthorized|invalid.*key|rate.?limit.*exceeded.*day|monthly",
    re.I,
)

CITATION_LEAK_RE = re.compile(
    r"[（(]\s*(?:參見\s*)?(?:"
    r"V\.\s*S\.?|Pr[\.:]?|I\.\s*J\.?|V\.\s*J\.?|Cat\.?|Div\.?|C\.\s*P\.?|D\.\s*C\.?|Rev\.?|H\.\s*S\.?|Ps\.\s*[\d,\s\.]*|"
    r"《聖人言行》|《聖教日課》|《要理問答》|《耶穌言行》|《遵主聖範》|《聖綱鑑》|《聖教雜誌》"
    r")\s*[）)]"
)


def load_api_key() -> str:
    env_key = os.environ.get("OPENCODE_GO_API_KEY", "").strip()
    if env_key:
        return env_key
    cred_path = Path.home() / ".dsh" / ".credentials.yaml"
    if cred_path.exists():
        text = cred_path.read_text(encoding="utf-8")
        m = re.search(r'OPENCODE_GO_API_KEY\s*:\s*["\']?([^"\'\s#]+)', text)
        if m:
            return m.group(1).strip()
    raise RuntimeError("OPENCODE_GO_API_KEY not found in environment or ~/.dsh/.credentials.yaml")


def select_pilot_entries(entries: dict[str, list[dict[str, Any]]], target_n: int = 100) -> list[tuple[str, str]]:
    rng = random.Random(2026)
    selected: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(title: str, stratum: str) -> bool:
        if title in seen or title not in entries:
            return False
        seen.add(title)
        selected.append((title, stratum))
        return True

    for ch in ICONIC_CHARS:
        if sum(1 for _, s in selected if s == "A_char") >= 20:
            break
        if len(ch) == 1:
            add(ch, "A_char")
    rich_chars = [
        k for k, senses in entries.items()
        if len(k) == 1 and k not in seen and any(s.get("ex") for s in senses) and any(s.get("litEx") for s in senses)
    ]
    rng.shuffle(rich_chars)
    for ch in rich_chars:
        if sum(1 for _, s in selected if s == "A_char") >= 20:
            break
        add(ch, "A_char")

    for w in ICONIC_WORDS:
        if sum(1 for _, s in selected if s == "B_colloquial") >= 25:
            break
        if len(w) >= 2:
            add(w, "B_colloquial")
    extra_b = [
        k for k, senses in entries.items()
        if 2 <= len(k) <= 4 and k not in seen and any(s.get("g", "").strip() for s in senses)
    ]
    rng.shuffle(extra_b)
    for w in extra_b:
        if sum(1 for _, s in selected if s == "B_colloquial") >= 25:
            break
        add(w, "B_colloquial")

    c_pool = [
        k for k, senses in entries.items()
        if k not in seen and any(SINOLOGY_RE.search(str(s.get("g", ""))) for s in senses)
    ]
    c_chars = [k for k in c_pool if len(k) == 1]
    c_words = [k for k in c_pool if len(k) >= 2]
    rng.shuffle(c_chars)
    rng.shuffle(c_words)
    for k in c_chars[:6] + c_words:
        if sum(1 for _, s in selected if s == "C_sinology_catholic") >= 20:
            break
        add(k, "C_sinology_catholic")

    d_pool = []
    for k, senses in entries.items():
        if k in seen:
            continue
        blob = " ".join(
            [str(s.get("g", "")) for s in senses]
            + [str(ex.get("g", "")) for s in senses for ex in (s.get("ex") or [])]
        )
        if OCR_NOISE_RE.search(blob):
            d_pool.append(k)
    rng.shuffle(d_pool)
    for k in d_pool:
        if sum(1 for _, s in selected if s == "D_ocr_noise") >= 15:
            break
        add(k, "D_ocr_noise")

    e_pool = [k for k in entries if k not in seen]
    rng.shuffle(e_pool)
    for k in e_pool:
        if len(selected) >= target_n:
            break
        add(k, "E_random")

    return selected[:target_n]


def entry_weight(senses: list[dict[str, Any]]) -> int:
    w = 0
    for s in senses:
        w += 1 + len(s.get("ex") or []) + len(s.get("litEx") or [])
    return w


def build_batch_payload(titles_and_strata: list[tuple[str, str]], entries: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for title, _ in titles_and_strata:
        senses_in = []
        for si, s in enumerate(entries[title]):
            s_obj: dict[str, Any] = {
                "si": si,
                "hpp": s.get("hpp", ""),
                "r": s.get("r", ""),
                "g": s.get("g", ""),
            }
            if s.get("ex"):
                s_obj["ex"] = [
                    {"ei": ei, "h": ex.get("h", ""), "hpp": ex.get("hpp", ""), "g": ex.get("g", "")}
                    for ei, ex in enumerate(s["ex"])
                ]
            if s.get("litEx"):
                s_obj["litEx"] = [
                    {"li": li, "h": ex.get("h", ""), "hpp": ex.get("hpp", ""), "g": ex.get("g", "")}
                    for li, ex in enumerate(s["litEx"])
                ]
            senses_in.append(s_obj)
        payload.append({"id": title, "senses": senses_in})
    return payload


def normalize_sense_output(si_in: dict[str, Any], si_got: dict[str, Any]) -> dict[str, Any]:
    g_zh = str(si_got.get("gZh") or "").strip()
    damaged = bool(si_got.get("damaged"))
    ex_in = si_in.get("ex") or []
    lit_in = si_in.get("litEx") or []
    ex_zh = [str(x or "").strip() for x in (si_got.get("exZh") or [])] if ex_in else []
    lit_zh = [str(x or "").strip() for x in (si_got.get("litExZh") or [])] if lit_in else []

    check_texts = [g_zh, *ex_zh, *lit_zh]
    if not damaged and any(DAMAGED_META_RE.search(t) for t in check_texts):
        damaged = True

    out: dict[str, Any] = {
        "si": int(si_in["si"]),
        "gZh": g_zh,
        "damaged": damaged,
    }
    if ex_in:
        out["exZh"] = ex_zh
    if lit_in:
        out["litExZh"] = lit_zh
    return out


class FatalQuotaError(RuntimeError):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class TransientHTTPError(RuntimeError):
    def __init__(self, code: int, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def _call_chat_sync(
    base_url: str,
    api_key: str,
    model: str,
    reasoning_effort: str | None,
    batch_items: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    user_msg = "請將以下 JSON 條目逐條翻譯為繁體中文辭書語體，嚴格按規定 JSON 結構回傳：\n" + json.dumps(
        {"items": batch_items}, ensure_ascii=False
    )
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
    }
    if reasoning_effort:
        body["reasoning_effort"] = reasoning_effort

    req = urllib.request.Request(
        base_url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "HakkaHistoricalDicts-Translator/0.2",
            "x-opencode-session": SESSION_ID,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        if reasoning_effort and exc.code == 400 and "reasoning" in err_body.lower():
            return _call_chat_sync(base_url, api_key, model, None, batch_items)
        retry_after: float | None = None
        ra_hdr = exc.headers.get("Retry-After") if exc.headers else None
        if ra_hdr:
            try:
                retry_after = float(ra_hdr)
            except ValueError:
                retry_after = None
        if exc.code in (401, 402, 403) or (exc.code in (400, 429) and QUOTA_ERR_RE.search(err_body)):
            raise FatalQuotaError(exc.code, f"HTTP {exc.code}: {err_body}") from exc
        if exc.code == 429 or exc.code >= 500:
            raise TransientHTTPError(exc.code, f"HTTP {exc.code}: {err_body}", retry_after) from exc
        raise RuntimeError(f"HTTP {exc.code}: {err_body}") from exc

    data = json.loads(raw)
    msg = data["choices"][0]["message"]
    content = msg.get("content") or ""
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.S).strip()
    parsed = json.loads(content)
    usage = data.get("usage") or {}
    return parsed, usage


def validate_batch_response(
    batch_items: list[dict[str, Any]],
    parsed: dict[str, Any],
) -> tuple[dict[str, list[dict[str, Any]]], set[str], list[str]]:
    errors: list[str] = []
    out_items = parsed.get("items")
    if not isinstance(out_items, list):
        return {}, {str(inp["id"]) for inp in batch_items}, ["Missing top-level 'items' list"]

    out_by_id: dict[str, list[dict[str, Any]]] = {}
    for item in out_items:
        if isinstance(item, dict) and "id" in item and isinstance(item.get("senses"), list):
            out_by_id[str(item["id"])] = item["senses"]

    valid_by_id: dict[str, list[dict[str, Any]]] = {}
    bad_ids: set[str] = set()
    for inp in batch_items:
        tid = str(inp["id"])
        if tid not in out_by_id:
            errors.append(f"Missing id={tid}")
            bad_ids.add(tid)
            continue
        in_senses = inp["senses"]
        got_senses = out_by_id[tid]
        if len(got_senses) != len(in_senses):
            errors.append(f"Sense count mismatch for {tid}: expected {len(in_senses)}, got {len(got_senses)}")
            bad_ids.add(tid)
            continue
        entry_ok = True
        norm_senses: list[dict[str, Any]] = []
        for si, (si_in, si_got) in enumerate(zip(in_senses, got_senses)):
            if not isinstance(si_got, dict):
                errors.append(f"Invalid sense obj for {tid}[{si}]")
                entry_ok = False
                break
            g_zh = str(si_got.get("gZh") or "").strip()
            if not g_zh:
                errors.append(f"Empty gZh for {tid}[{si}]")
                entry_ok = False
                break
            exp_ex = len(si_in.get("ex") or [])
            got_ex = si_got.get("exZh") or []
            if not isinstance(got_ex, list) or exp_ex != len(got_ex):
                errors.append(f"exZh len mismatch for {tid}[{si}]: {exp_ex} vs {len(got_ex) if isinstance(got_ex, list) else type(got_ex).__name__}")
                entry_ok = False
                break
            if exp_ex and any(not str(x or "").strip() for x in got_ex):
                errors.append(f"Empty exZh item for {tid}[{si}]")
                entry_ok = False
                break
            exp_lit = len(si_in.get("litEx") or [])
            got_lit = si_got.get("litExZh") or []
            if not isinstance(got_lit, list) or exp_lit != len(got_lit):
                errors.append(f"litExZh len mismatch for {tid}[{si}]: {exp_lit} vs {len(got_lit) if isinstance(got_lit, list) else type(got_lit).__name__}")
                entry_ok = False
                break
            if exp_lit and any(not str(x or "").strip() for x in got_lit):
                errors.append(f"Empty litExZh item for {tid}[{si}]")
                entry_ok = False
                break
            norm_senses.append(normalize_sense_output(si_in, si_got))
        if entry_ok:
            valid_by_id[tid] = norm_senses
        else:
            bad_ids.add(tid)
    return valid_by_id, bad_ids, errors


def _extract_usage(usage: dict[str, Any]) -> dict[str, int]:
    return {
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "cached_tokens": int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
    }


def _add_usage(acc: dict[str, int], delta: dict[str, int]) -> None:
    for k in ("prompt_tokens", "completion_tokens", "cached_tokens"):
        acc[k] += delta.get(k, 0)


async def _call_with_backoff(
    base_url: str,
    key_box: list[str],
    model: str,
    reasoning_effort: str | None,
    batch_items: list[dict[str, Any]],
    abort_event: asyncio.Event,
    max_attempts: int = 4,
) -> tuple[dict[str, Any], dict[str, int], int, int]:
    """Returns (parsed, usage_dict, retry_count, count_429)."""
    retries = 0
    hits_429 = 0
    key_reloaded = False
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        if abort_event.is_set():
            raise FatalQuotaError(0, "Aborted due to prior fatal quota/auth error")
        try:
            parsed, usage = await asyncio.to_thread(
                _call_chat_sync, base_url, key_box[0], model, reasoning_effort, batch_items
            )
            return parsed, _extract_usage(usage), retries, hits_429
        except FatalQuotaError as exc:
            last_exc = exc
            if not key_reloaded:
                try:
                    fresh_key = load_api_key()
                except Exception:
                    fresh_key = ""
                if fresh_key and fresh_key != key_box[0]:
                    key_box[0] = fresh_key
                    key_reloaded = True
                    print("[INFO] Detected updated API key on disk; retrying...", flush=True)
                    continue
            raise
        except TransientHTTPError as exc:
            last_exc = exc
            if exc.code == 429:
                hits_429 += 1
            if attempt >= max_attempts:
                raise
            retries += 1
            wait_s = exc.retry_after if exc.retry_after is not None else min(60.0, (2.0 ** attempt) + random.uniform(0.2, 1.4))
            await asyncio.sleep(wait_s)
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            last_exc = exc
            if attempt >= max_attempts:
                raise
            retries += 1
            await asyncio.sleep(min(30.0, 1.5 * attempt + random.uniform(0.2, 1.0)))
    assert last_exc is not None
    raise last_exc


def _log_nonfatal_error(err_counter: list[int], msg: str) -> None:
    err_counter[0] += 1
    if err_counter[0] <= 5 or err_counter[0] % 20 == 0:
        print(f"  [ERROR #{err_counter[0]}] {msg}", flush=True)


async def process_batch(
    sem: asyncio.Semaphore,
    bidx: int,
    total_batches: int,
    titles_strata: list[tuple[str, str]],
    entries: dict[str, list[dict[str, Any]]],
    base_url: str,
    key_box: list[str],
    model: str,
    reasoning_effort: str | None,
    include_stratum: bool,
    verbose: bool,
    abort_event: asyncio.Event,
    err_counter: list[int],
) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, int], list[str]]:
    batch_items = build_batch_payload(titles_strata, entries)
    stratum_map = {t: s for t, s in titles_strata}
    usage_tot = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}
    stats = {"retries": 0, "hits_429": 0, "fallbacks": 0, "failed_entries": 0}
    errs: list[str] = []

    if abort_event.is_set():
        return [], usage_tot, stats, errs

    async with sem:
        if abort_event.is_set():
            return [], usage_tot, stats, errs

        t0 = time.monotonic()
        collected: dict[str, list[dict[str, Any]]] = {}
        pending_ids = [t for t, _ in titles_strata]
        allow_fallback = False

        # Up to 2 batch-level attempts (each has HTTP backoff internally)
        for b_try in range(1, 3):
            if not pending_ids or abort_event.is_set():
                break
            sub_items = [it for it in batch_items if str(it["id"]) in set(pending_ids)]
            try:
                parsed, u, r_cnt, h429 = await _call_with_backoff(
                    base_url, key_box, model, reasoning_effort, sub_items, abort_event, max_attempts=4
                )
                _add_usage(usage_tot, u)
                stats["retries"] += r_cnt
                stats["hits_429"] += h429
                valid_by_id, bad_ids, val_errors = validate_batch_response(sub_items, parsed)
                collected.update(valid_by_id)
                pending_ids = [tid for tid in pending_ids if tid in bad_ids]
                if val_errors and pending_ids:
                    allow_fallback = True
                    if b_try == 1 and len(pending_ids) > 1:
                        stats["retries"] += 1
                        if verbose:
                            print(f"  [batch {bidx+1}/{total_batches}] validation retry for {len(pending_ids)} ids: {val_errors[:2]}", flush=True)
                        await asyncio.sleep(1.0 + random.uniform(0.1, 0.5))
                    else:
                        errs.extend(val_errors[:3])
                        _log_nonfatal_error(err_counter, f"batch {bidx+1}/{total_batches} validation: {val_errors[:2]}")
                else:
                    allow_fallback = False
            except FatalQuotaError as exc:
                safe_msg = str(exc).replace(key_box[0], "[REDACTED]")[:300]
                if not abort_event.is_set():
                    print(f"[FATAL/QUOTA] {safe_msg}", flush=True)
                abort_event.set()
                errs.append(f"FATAL/QUOTA: {safe_msg}")
                return [], usage_tot, stats, errs
            except json.JSONDecodeError as exc:
                allow_fallback = True
                msg = str(exc)[:180]
                if b_try == 1 and len(pending_ids) > 1:
                    stats["retries"] += 1
                    if verbose:
                        print(f"  [batch {bidx+1}/{total_batches}] JSON decode error ({msg}), retrying", flush=True)
                    await asyncio.sleep(1.5 + random.uniform(0.2, 0.8))
                else:
                    errs.append(f"Batch {bidx+1} JSON error: {msg}")
                    _log_nonfatal_error(err_counter, f"batch {bidx+1}/{total_batches} JSON error: {msg}")
                    break
            except Exception as exc:
                allow_fallback = False
                msg = str(exc).replace(key_box[0], "[REDACTED]")[:180]
                if b_try == 1 and len(pending_ids) > 1:
                    stats["retries"] += 1
                    if verbose:
                        print(f"  [batch {bidx+1}/{total_batches}] batch error ({msg}), retrying", flush=True)
                    await asyncio.sleep(1.5 + random.uniform(0.2, 0.8))
                else:
                    errs.append(f"Batch {bidx+1} error: {msg}")
                    _log_nonfatal_error(err_counter, f"batch {bidx+1}/{total_batches} HTTP/transport error: {msg}")
                    stats["failed_entries"] += len(pending_ids)
                    break

        # Automatic single-entry fallback ONLY for JSON decode / schema validation failures
        if allow_fallback and pending_ids and not abort_event.is_set():
            still_bad: list[str] = []
            for tid in pending_ids:
                if abort_event.is_set():
                    break
                stats["fallbacks"] += 1
                one_item = [it for it in batch_items if str(it["id"]) == tid]
                ok_one = False
                last_one_err = ""
                for s_try in range(1, 3):
                    try:
                        parsed, u, r_cnt, h429 = await _call_with_backoff(
                            base_url, key_box, model, reasoning_effort, one_item, abort_event, max_attempts=3
                        )
                        _add_usage(usage_tot, u)
                        stats["retries"] += r_cnt
                        stats["hits_429"] += h429
                        valid_by_id, bad_ids, val_errors = validate_batch_response(one_item, parsed)
                        if tid in valid_by_id:
                            collected[tid] = valid_by_id[tid]
                            ok_one = True
                            break
                        last_one_err = "; ".join(val_errors[:2])
                    except FatalQuotaError as exc:
                        safe_msg = str(exc).replace(key_box[0], "[REDACTED]")[:300]
                        if not abort_event.is_set():
                            print(f"[FATAL/QUOTA] {safe_msg}", flush=True)
                        abort_event.set()
                        errs.append(f"FATAL/QUOTA: {safe_msg}")
                        break
                    except Exception as exc:
                        last_one_err = str(exc).replace(key_box[0], "[REDACTED]")[:140]
                    await asyncio.sleep(1.0 * s_try)
                if not ok_one and not abort_event.is_set():
                    still_bad.append(tid)
                    errs.append(f"Fallback failed for {tid}: {last_one_err}")
                    _log_nonfatal_error(err_counter, f"fallback failed for {tid}: {last_one_err}")
            stats["failed_entries"] += len(still_bad)

        rows: list[dict[str, Any]] = []
        for title, _ in titles_strata:
            if title in collected:
                rec: dict[str, Any] = {"id": title, "senses": collected[title]}
                if include_stratum:
                    rec["stratum"] = stratum_map[title]
                rows.append(rec)

        dt = time.monotonic() - t0
        if verbose:
            fb_str = f" fb={stats['fallbacks']}" if stats["fallbacks"] else ""
            err_str = f" fail={stats['failed_entries']}" if stats["failed_entries"] else ""
            print(
                f"  [batch {bidx+1}/{total_batches}] ok={len(rows)}/{len(titles_strata)} "
                f"dt={dt:.1f}s tok_in={usage_tot['prompt_tokens']} tok_out={usage_tot['completion_tokens']}"
                f"{fb_str}{err_str}",
                flush=True,
            )
        return rows, usage_tot, stats, errs


def strip_refs_for_residual_check(zh: str) -> str:
    # Strip cross-references like （參見 Fâc） and botanical Latin names in parentheses like (Sapindus Mukorossi)
    s = re.sub(r"[（(]\s*(?:參見|参見|參|cf\.)[^）)]*[）)]", "", zh)
    s = re.sub(r"\([A-Z][a-z]+(?:\s+[A-Za-z]+){0,3}\)", "", s)
    return s


def build_qa_and_report(
    selected: list[tuple[str, str]],
    entries: dict[str, list[dict[str, Any]]],
    results: dict[str, dict[str, Any]],
    totals: dict[str, int],
    wall_s: float,
    model: str,
    reasoning_effort: str | None,
    report_path: Path | None,
    title_label: str,
) -> dict[str, Any]:
    aligned_entries = 0
    senses_total = 0
    senses_aligned = 0
    ex_total = 0
    ex_aligned = 0
    lit_total = 0
    lit_aligned = 0
    damaged_list: list[tuple[str, int, str, str]] = []
    residual_list: list[tuple[str, int, str, list[str], str]] = []
    citation_leak_list: list[tuple[str, int, str, list[str], str]] = []
    ratio_list: list[tuple[str, int, int, int, str, str]] = []

    stratum_counts = Counter(st for _, st in selected)
    full_detail = len(selected) <= 500
    lines: list[str] = [
        f"# {title_label}（n={len(selected):,}）",
        "",
        f"- **模型**：`opencode-go / {model}`（`reasoning_effort={reasoning_effort}`）",
        f"- **樣本構成**：`{dict(stratum_counts)}`",
        f"- **耗時**：`{wall_s:.1f}s`（`{wall_s/60:.1f} min`）",
        f"- **Token 消耗（本次運行）**：input `{totals['prompt_tokens']:,}`（cached `{totals['cached_tokens']:,}`）· output `{totals['completion_tokens']:,}` · total `{totals['prompt_tokens'] + totals['completion_tokens']:,}`",
    ]

    body_sections: dict[str, list[str]] = {}
    stratum_titles = {
        "A_char": "A. 單字（核心字頭＋例句／文言書證）",
        "B_colloquial": "B. 口語複詞",
        "C_sinology_catholic": "C. 漢學專名／教會術語／縮略語",
        "D_ocr_noise": "D. 含輕度 OCR 雜訊壓力樣本",
        "E_random": "E. 隨機詞條",
        "verify_fixes": "修復驗證樣本",
    }

    for title, stratum in selected:
        src_senses = entries[title]
        got_rec = results.get(title)
        got_senses = got_rec["senses"] if got_rec else []
        senses_total += len(src_senses)
        ok_entry = len(got_senses) == len(src_senses)
        if ok_entry:
            aligned_entries += 1

        sec_lines = body_sections.setdefault(stratum, []) if full_detail else []
        if full_detail:
            sec_lines.append(f"### `{title}`")

        for si, src_s in enumerate(src_senses):
            got_s = got_senses[si] if si < len(got_senses) else None
            g_fr = str(src_s.get("g", ""))
            hpp = str(src_s.get("hpp", ""))
            r_raw = str(src_s.get("r", ""))
            g_zh = str(got_s.get("gZh", "")) if got_s else ""
            damaged = bool(got_s.get("damaged")) if got_s else False
            if g_zh:
                senses_aligned += 1
            if damaged:
                damaged_list.append((title, si, g_fr, g_zh))
            zh_clean = strip_refs_for_residual_check(g_zh)
            res_hits = FR_RESIDUAL_RE.findall(zh_clean)
            if res_hits:
                residual_list.append((title, si, "gZh", res_hits, g_zh))
            if g_fr and g_zh and len(g_zh) > max(45, len(g_fr) * 0.95):
                ratio_list.append((title, si, len(g_fr), len(g_zh), g_fr, g_zh))

            if full_detail:
                flag_str = " ⚠️ `damaged`" if damaged else ""
                sec_lines.append(f"- **{si+1}.** `{hpp}` *(原書 {r_raw})*{flag_str}")
                sec_lines.append(f"  - **FR**: {g_fr}")
                sec_lines.append(f"  - **中**: {g_zh or '（缺失）'}")

            in_ex = src_s.get("ex") or []
            got_ex = (got_s.get("exZh") or []) if got_s else []
            ex_total += len(in_ex)
            if len(got_ex) == len(in_ex):
                ex_aligned += len(in_ex)
            for ei, ex in enumerate(in_ex):
                ex_zh = got_ex[ei] if ei < len(got_ex) else ""
                if ex_zh:
                    c_hits = CITATION_LEAK_RE.findall(ex_zh)
                    if c_hits:
                        citation_leak_list.append((title, si, f"ex[{ei}]", c_hits, ex_zh))
                    r_hits = FR_RESIDUAL_RE.findall(strip_refs_for_residual_check(ex_zh))
                    if r_hits:
                        residual_list.append((title, si, f"ex[{ei}]", r_hits, ex_zh))
                if full_detail:
                    sec_lines.append(
                        f"    - 例 `{ex.get('h','')}` (`{ex.get('hpp','')}`): _{ex.get('g','')}_ → **{ex_zh or '（缺失）'}**"
                    )

            in_lit = src_s.get("litEx") or []
            got_lit = (got_s.get("litExZh") or []) if got_s else []
            lit_total += len(in_lit)
            if len(got_lit) == len(in_lit):
                lit_aligned += len(in_lit)
            for li, ex in enumerate(in_lit):
                li_zh = got_lit[li] if li < len(got_lit) else ""
                if li_zh:
                    c_hits = CITATION_LEAK_RE.findall(li_zh)
                    if c_hits:
                        citation_leak_list.append((title, si, f"litEx[{li}]", c_hits, li_zh))
                    r_hits = FR_RESIDUAL_RE.findall(strip_refs_for_residual_check(li_zh))
                    if r_hits:
                        residual_list.append((title, si, f"litEx[{li}]", r_hits, li_zh))
                if full_detail:
                    sec_lines.append(
                        f"    - 文 `{ex.get('h','')}` (`{ex.get('hpp','')}`): _{ex.get('g','')}_ → **{li_zh or '（缺失）'}**"
                    )
        if full_detail:
            sec_lines.append("")

    missing_titles = [t for t, _ in selected if t not in results]
    qa = {
        "aligned_entries": f"{aligned_entries}/{len(selected)}",
        "missing_entries": len(missing_titles),
        "senses_translated": f"{senses_aligned}/{senses_total}",
        "ex_aligned": f"{ex_aligned}/{ex_total}",
        "lit_aligned": f"{lit_aligned}/{lit_total}",
        "damaged_count": len(damaged_list),
        "residual_fr_count": len(residual_list),
        "citation_leak_count": len(citation_leak_list),
        "suspicious_length_count": len(ratio_list),
        "totals": totals,
        "wall_s": round(wall_s, 2),
    }

    lines += [
        "",
        "## 自動質檢指標（QA）",
        f"- 詞頭結構對齊：**`{qa['aligned_entries']}`**（缺失 `{len(missing_titles)}`）",
        f"- 義項完整譯出：**`{qa['senses_translated']}`**",
        f"- 口語例句對齊：**`{qa['ex_aligned']}`**",
        f"- 文言書證對齊：**`{qa['lit_aligned']}`**",
        f"- 標記 `damaged: true`：**`{len(damaged_list)}`**",
        f"- 疑似殘留法語詞：**`{len(residual_list)}`**",
        f"- 例句／書證書目標籤重複洩漏：**`{len(citation_leak_list)}`**",
        f"- 疑似過度擴寫（長度比異常）：**`{len(ratio_list)}`**",
        "",
    ]

    cap = 30
    if missing_titles:
        lines.append(f"### 缺失詞頭（顯示前 {min(cap, len(missing_titles))}/{len(missing_titles)}）")
        lines.append(", ".join(f"`{t}`" for t in missing_titles[:cap]))
        lines.append("")
    if damaged_list:
        lines.append(f"### 標記 `damaged: true` 的條目（顯示前 {min(cap, len(damaged_list))}/{len(damaged_list)}）")
        for t, si, fr, zh in damaged_list[:cap]:
            lines.append(f"- `{t}`[{si}]: FR `{fr[:80]}` → 中 `{zh[:80]}`")
        lines.append("")
    if citation_leak_list:
        lines.append(f"### 例句／書證書目標籤洩漏（顯示前 {min(cap, len(citation_leak_list))}/{len(citation_leak_list)}）")
        for t, si, field, hits, zh in citation_leak_list[:cap]:
            lines.append(f"- `{t}`[{si}].{field} ({hits}): `{zh[:120]}`")
        lines.append("")
    if residual_list:
        lines.append(f"### 疑似殘留法語詞（顯示前 {min(cap, len(residual_list))}/{len(residual_list)}）")
        for t, si, field, hits, zh in residual_list[:cap]:
            lines.append(f"- `{t}`[{si}].{field} ({hits}): `{zh[:120]}`")
        lines.append("")
    if ratio_list:
        lines.append(f"### 疑似長度比異常（顯示前 {min(cap, len(ratio_list))}/{len(ratio_list)}）")
        for t, si, lf, lz, fr, zh in ratio_list[:cap]:
            lines.append(f"- `{t}`[{si}] (FR={lf}, 中={lz}): FR `{fr[:100]}` → 中 `{zh[:100]}`")
        lines.append("")

    if full_detail:
        for key in body_sections:
            lines.append(f"## {stratum_titles.get(key, key)}")
            lines.append("")
            lines.extend(body_sections[key])
    else:
        rng = random.Random(20261231)
        spot_pool = [t for t, _ in selected if t in results]
        spot_picks = rng.sample(spot_pool, min(20, len(spot_pool)))
        lines.append("## 隨機抽檢（20 條）")
        lines.append("")
        for t in spot_picks:
            src_senses = entries[t]
            got_senses = results[t]["senses"]
            lines.append(f"### `{t}`")
            for si, (ss, gs) in enumerate(zip(src_senses, got_senses)):
                flag = " ⚠️ `damaged`" if gs.get("damaged") else ""
                lines.append(f"- **{si+1}.** FR: `{ss.get('g','')}` → **中**: {gs.get('gZh','')}{flag}")
            lines.append("")

    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return qa


def load_jsonl_results(path: Path) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return results
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict) and "id" in obj and isinstance(obj.get("senses"), list):
                results[str(obj["id"])] = obj
        except json.JSONDecodeError:
            continue
    return results


def merge_into_bundle(
    input_path: Path,
    jsonl_path: Path,
    output_path: Path,
    version_bump: str = "0.2.0",
) -> dict[str, int]:
    bundle = json.loads(gzip.decompress(input_path.read_bytes()).decode("utf-8"))
    if version_bump:
        bundle["version"] = version_bump
    entries: dict[str, list[dict[str, Any]]] = bundle["entries"]
    results = load_jsonl_results(jsonl_path)

    stats = {
        "entries_total": len(entries),
        "entries_merged": 0,
        "entries_missing": 0,
        "senses_merged": 0,
        "senses_damaged": 0,
        "ex_merged": 0,
        "ex_damaged": 0,
        "lit_merged": 0,
        "lit_damaged": 0,
    }
    for title, senses in entries.items():
        rec = results.get(title)
        if not rec or len(rec.get("senses") or []) != len(senses):
            stats["entries_missing"] += 1
            continue
        stats["entries_merged"] += 1
        for src_s, got_s in zip(senses, rec["senses"]):
            # Never mutate original French `g`
            any_sub_dmg = False
            in_ex = src_s.get("ex") or []
            got_ex = got_s.get("exZh") or []
            if len(in_ex) == len(got_ex):
                for ex_obj, ex_zh_raw in zip(in_ex, got_ex):
                    ex_zh = str(ex_zh_raw).strip()
                    ex_obj["gZh"] = ex_zh
                    stats["ex_merged"] += 1
                    if DAMAGED_META_RE.search(ex_zh):
                        ex_obj["dmg"] = True
                        stats["ex_damaged"] += 1
                        any_sub_dmg = True
                    else:
                        ex_obj.pop("dmg", None)
            in_lit = src_s.get("litEx") or []
            got_lit = got_s.get("litExZh") or []
            if len(in_lit) == len(got_lit):
                for lit_obj, lit_zh_raw in zip(in_lit, got_lit):
                    lit_zh = str(lit_zh_raw).strip()
                    lit_obj["gZh"] = lit_zh
                    stats["lit_merged"] += 1
                    if DAMAGED_META_RE.search(lit_zh):
                        lit_obj["dmg"] = True
                        stats["lit_damaged"] += 1
                        any_sub_dmg = True
                    else:
                        lit_obj.pop("dmg", None)

            g_zh = str(got_s.get("gZh") or "").strip()
            if g_zh:
                src_s["gZh"] = g_zh
                stats["senses_merged"] += 1
            if DAMAGED_META_RE.search(g_zh) or (bool(got_s.get("damaged")) and not any_sub_dmg):
                src_s["dmg"] = True
                stats["senses_damaged"] += 1
            else:
                src_s.pop("dmg", None)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    tmp_path.replace(output_path)
    stats["raw_bytes"] = len(raw)
    stats["output_bytes"] = output_path.stat().st_size
    return stats


def rewrite_dedup_jsonl(path: Path, results: dict[str, dict[str, Any]], ordered_ids: list[str]) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    seen: set[str] = set()
    with tmp_path.open("w", encoding="utf-8") as fout:
        for tid in ordered_ids:
            if tid in results and tid not in seen:
                fout.write(json.dumps(results[tid], ensure_ascii=False) + "\n")
                seen.add(tid)
        for tid, rec in results.items():
            if tid not in seen:
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                seen.add(tid)
    tmp_path.replace(path)


def make_batches(
    todo: list[tuple[str, str]],
    entries: dict[str, list[dict[str, Any]]],
    char_batch_size: int,
    word_batch_size: int,
) -> list[list[tuple[str, str]]]:
    chars = [(t, s) for t, s in todo if len(t) == 1]
    words = [(t, s) for t, s in todo if len(t) > 1]
    # Heavy-first ordering reduces tail latency from very long single chars
    chars.sort(key=lambda pair: entry_weight(entries[pair[0]]), reverse=True)
    words.sort(key=lambda pair: entry_weight(entries[pair[0]]), reverse=True)

    batches: list[list[tuple[str, str]]] = []
    for i in range(0, len(chars), max(1, char_batch_size)):
        batches.append(chars[i : i + max(1, char_batch_size)])
    for i in range(0, len(words), max(1, word_batch_size)):
        batches.append(words[i : i + max(1, word_batch_size)])
    return batches


async def async_main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--out-jsonl", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--report-md", type=Path, default=None)
    ap.add_argument("--pilot", type=int, default=100)
    ap.add_argument("--verify-fixes", action="store_true", help="Run 10-entry check covering the 3 prompt polish fixes")
    ap.add_argument("--full", action="store_true", help="Translate all entries in input bundle (resumable)")
    ap.add_argument("--qa-only", action="store_true", help="Skip API calls; run QA on existing --out-jsonl")
    ap.add_argument("--retranslate-ids", default="", help="Comma-separated headwords to force re-translation and deduplicate")
    ap.add_argument("--retranslate-file", type=Path, default=None, help="Newline-delimited file of headwords to force re-translation and deduplicate")
    ap.add_argument("--merge-bundle", type=Path, default=None, help="Write merged bundle (with gZh/dmg) to this path")
    ap.add_argument("--merge-only", action="store_true", help="Only run merge step without API calls")
    ap.add_argument("--version-bump", default="0.2.0", help="Bundle version written during merge")
    ap.add_argument("--char-batch-size", type=int, default=8)
    ap.add_argument("--word-batch-size", type=int, default=25)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL)
    args = ap.parse_args()

    if args.merge_only:
        if not args.merge_bundle:
            raise SystemExit("--merge-only requires --merge-bundle <path>")
        stats = merge_into_bundle(args.input, args.out_jsonl, args.merge_bundle, version_bump=args.version_bump)
        print("=== MERGE SUMMARY ===", flush=True)
        print(json.dumps(stats, ensure_ascii=False, indent=2), flush=True)
        return

    bundle = json.loads(gzip.decompress(args.input.read_bytes()).decode("utf-8"))
    entries: dict[str, list[dict[str, Any]]] = bundle["entries"]

    if args.verify_fixes:
        selected = [(t, "verify_fixes") for t in VERIFY_FIXES_TITLES if t in entries]
        include_stratum = True
        title_label = "Rey (1926) Prompt 修復 10 條核驗報告"
    elif args.full:
        selected = [(t, "char" if len(t) == 1 else "word") for t in entries]
        include_stratum = False
        title_label = "Rey (1926)《客法大辭典》全量法→繁中翻譯 QA 報告"
    else:
        selected = select_pilot_entries(entries, args.pilot)
        include_stratum = True
        title_label = "Rey (1926)《客法大辭典》法→繁中試樣翻譯評估報告"

    print(f"Selected {len(selected):,} entries: {dict(Counter(s for _, s in selected))}", flush=True)

    retranslate_set = {x.strip() for x in args.retranslate_ids.split(",") if x.strip()}
    if args.retranslate_file and args.retranslate_file.exists():
        for ln in args.retranslate_file.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                retranslate_set.add(ln.strip())
    args.out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    results = load_jsonl_results(args.out_jsonl)
    todo = [(t, s) for t, s in selected if (t not in results or t in retranslate_set)]
    print(
        f"Resumed {len(results):,} cached; remaining {len(todo):,} entries"
        + (f" (forced retranslate={len(retranslate_set)})" if retranslate_set else "")
        + "...",
        flush=True,
    )

    totals = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}
    run_stats = {"retries": 0, "hits_429": 0, "fallbacks": 0, "failed_entries": 0}
    eff = None if args.reasoning_effort.lower() == "none" else args.reasoning_effort
    all_errors: list[str] = []
    t_start = time.monotonic()

    abort_event = asyncio.Event()
    if todo and not args.qa_only:
        key_box = [load_api_key()]
        err_counter = [0]
        batches = make_batches(todo, entries, args.char_batch_size, args.word_batch_size)
        n_char_batches = sum(1 for b in batches if len(b[0][0]) == 1)
        n_word_batches = len(batches) - n_char_batches
        print(
            f"Scheduled {len(batches):,} batches ({n_char_batches} char batches @ {args.char_batch_size}, "
            f"{n_word_batches} word batches @ {args.word_batch_size}), concurrency={args.concurrency}, "
            f"reasoning_effort={eff}",
            flush=True,
        )

        sem = asyncio.Semaphore(args.concurrency)
        verbose = len(batches) <= 20
        tasks = [
            asyncio.create_task(
                process_batch(
                    sem, bi, len(batches), b, entries, args.base_url, key_box,
                    args.model, eff, include_stratum, verbose, abort_event, err_counter,
                )
            )
            for bi, b in enumerate(batches)
        ]

        done_batches = 0
        done_entries = 0
        total_todo = len(todo)
        last_log_t = t_start
        with args.out_jsonl.open("a", encoding="utf-8") as fout:
            for fut in asyncio.as_completed(tasks):
                rows, usage, st, errs = await fut
                done_batches += 1
                done_entries += len(rows)
                _add_usage(totals, usage)
                for k in run_stats:
                    run_stats[k] += st[k]
                all_errors.extend(errs)
                for r in rows:
                    results[str(r["id"])] = r
                    fout.write(json.dumps(r, ensure_ascii=False) + "\n")
                fout.flush()

                now_t = time.monotonic()
                if not verbose and (
                    done_batches == 1
                    or done_batches % 10 == 0
                    or (now_t - last_log_t) >= 30.0
                    or done_batches == len(batches)
                ):
                    last_log_t = now_t
                    elapsed = now_t - t_start
                    rate = done_batches / max(0.001, elapsed)
                    eta_min = (len(batches) - done_batches) / max(1e-6, rate) / 60.0
                    pct = 100.0 * done_batches / len(batches)
                    print(
                        f"[progress {done_batches}/{len(batches)} ({pct:.1f}%)] "
                        f"entries={done_entries:,}/{total_todo:,} elapsed={elapsed/60:.1f}m eta={eta_min:.1f}m "
                        f"tok_in={totals['prompt_tokens']:,}(cached {totals['cached_tokens']:,}) "
                        f"tok_out={totals['completion_tokens']:,} "
                        f"retries={run_stats['retries']} 429={run_stats['hits_429']} "
                        f"fb={run_stats['fallbacks']} fail={run_stats['failed_entries']}",
                        flush=True,
                    )

    if abort_event.is_set():
        print(
            f"\n[ABORTED] Stopped due to fatal quota/auth error. "
            f"Saved checkpoint: {len(results):,}/{len(selected):,} entries in {args.out_jsonl}",
            flush=True,
        )
        raise SystemExit(2)

    if retranslate_set and not args.qa_only:
        rewrite_dedup_jsonl(args.out_jsonl, results, [t for t, _ in selected])
        print(f"Deduplicated {args.out_jsonl} -> {len(results):,} unique entries", flush=True)

    wall_s = time.monotonic() - t_start
    qa = build_qa_and_report(selected, entries, results, totals, wall_s, args.model, eff, args.report_md, title_label)
    qa["run_stats"] = run_stats
    print("\n=== QA SUMMARY ===", flush=True)
    print(json.dumps(qa, ensure_ascii=False, indent=2), flush=True)
    if all_errors:
        print(f"Warnings/Errors ({len(all_errors)}):", all_errors[:15], flush=True)
    if args.report_md:
        print(f"Report written to: {args.report_md}", flush=True)
    if args.merge_bundle:
        stats = merge_into_bundle(args.input, args.out_jsonl, args.merge_bundle, version_bump=args.version_bump)
        print("\n=== MERGE SUMMARY ===", flush=True)
        print(json.dumps(stats, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    asyncio.run(async_main())
