# 客家話歷史辭書數據集｜Hakka-Historical-Dicts

Structured public-domain Hakka historical dictionaries with original book
romanizations, **Hakka Pinyin Plus (H++)** conversions, verbatim glosses and
examples, and proofreading indices — built for seamless integration with
[`OpenHakka`](https://openhakka.com) and comparative Hakka linguistics.

公有領域客家歷史辭書的結構化數據集，收錄原書讀音、**擴展客拼（H++）**轉換、原書釋義與例句，以及待校勘索引，作為 [`OpenHakka-web`](https://github.com/HakkaCL/OpenHakka-web) 歷史辭書分片與跨時期客家方言研究的統一數據源，並與 [`Hakka-Char-Tables`](https://github.com/HakkaCL/Hakka-Char-Tables)、[`Hakka-Word-Tables`](https://github.com/HakkaCL/Hakka-Word-Tables)、[`Hakka-CLDF`](https://github.com/HakkaCL/Hakka-CLDF) 及 [`hakka`](https://github.com/HakkaCL/hakka) 採同一套 H++ 體例與分倉架構。

## 收錄清單

| 代碼 | 書目 | 年代 | 方言 | 條目數 | 檔案 | 狀態 |
|---|---|---:|---|---:|---|---|
| `rey1926` | 雷卻利（Ch. Rey）《客法大辭典》(*Dictionnaire Chinois-Français dialecte Hac-ka*) | 1926 | 嘉應州 | 33,328 | [`data/rey1926/rey1926.json.gz`](data/rey1926/rey1926.json.gz) | 已收錄（v0.3.0） |
| `maciver1926` | 紀多納（D. MacIver）《客英大辭典》(*A Chinese-English Dictionary: Hakka-Dialect*, rev. M. C. MacKenzie) | 1926 | 嘉應州 | 33,281 | [`data/maciver1926/maciver1926.json.gz`](data/maciver1926/maciver1926.json.gz) | 已收錄（v0.2.0） |
| `schaank1897` | S. H. Schaank《陸豐方言》(*Het Loeh-Foeng-Dialect*) | 1897 | 陸豐 | — | — | 規劃中 |

## 目錄結構

```text
data/
  rey1926/
    rey1926.json.gz      # 結構化詞條（33,328 詞頭：單字 6,111 + 多字口語複詞 27,217，含 gZh 參考中譯）
    corrections.tsv      # 經程式化核驗的三層校勘補丁表（高頻字音 OCR 規則 + 跨行搶救／低頻錯字修復）
    ocr_issues.jsonl.gz  # Unihan 康熙部首/筆畫自動檢出的待校勘字頭與候選正字
    stats.json           # 數量、校驗與轉換準確率統計
  maciver1926/
    maciver1926.json.gz  # 結構化詞條（33,281 詞頭：單字 9,869 + 多字詞 23,412，含 gZh 參考中譯）
    corrections.tsv      # 三層校勘補丁表（char_syl_ocr + hw_char_patch + entry_patch，共 1,012 條）
    ocr_issues.jsonl.gz  # 缺字／IDS 待校勘字頭索引
    stats.json           # 數量、校驗與轉換準確率統計
docs/
  schema.md              # 數據格式規範與雷氏／紀氏注音 → H++ 轉換規則
scripts/
  parse_rey1926.py             # 確定性解析 v4、H++ 轉換與校勘補丁套用腳本
  translate_rey1926.py         # 非同步批次／增量法→繁中參考譯文生成、質檢與合併腳本
  audit_rey1926_ocr.py         # 第二層：音字互證 OCR 錯字聚類與疑難隊列匯出
  proofread_rey1926_ocr.py     # 第三層：低頻字音疑點保守審校腳本
  rescue_rey1926_context.py    # 第三層：跨行／斷詞原始 Markdown 上下文搶救腳本
  consolidate_rey1926_patches.py # 防幻覺程式化驗證與 corrections.tsv 彙總腳本
  parse_maciver1926.py         # MacIver (1926) 確定性解析、三層 H++ 校準與補丁套用腳本
  audit_maciver1926_ocr.py     # MacIver 第二層：音字互證與字頭疑點匯出
  proofread_maciver1926_ocr.py # MacIver 第三層：低頻詞條與單字字頭保守審校腳本
  consolidate_maciver1926_patches.py # MacIver 兩階段防幻覺驗證與 corrections.tsv 彙總腳本
  translate_maciver1926.py     # MacIver 非同步英→繁中參考譯文生成、質檢與合併腳本
```

## `rey1926` 概要

- **字頭與子條目**：自正文 1,417 頁解析 `8,987` 條字頭、`50,916` 條子條目（口語 `47,071` / 文言 `3,845`）；經 Unihan `kRSUnicode` 驗證後匯出信任字頭 `7,072` 條（含 `ok` 6,412、`stroke±1` 466、唯一聲韻部首復原 `recovered_unique` 276）。
- **雷氏注音 → 擴展客拼（H++）雙層轉換**：
  1. **規則層**：聲母、韻母、入聲韻尾與六調變音符號確定性轉換，保留嘉應州 `zh/ch/sh` 與 `z/c/s` 對立。
  2. **詞典校準層**：以 `1926綜合.tsv` 與梅縣音表進行單字級校驗與聲調對齊（不翻轉字頭送氣）。
  - 單讀音 `ok` 字頭校驗（`n=4,414`）：純規則聲韻準確率 **94.1%**、純規則含調 **79.1%**、雙層校準含調 **94.2%**。
  - 全庫 `166,412 / 166,412`（**100.00%**）音節通過 `@hakkacl/hakka`（`meixian`）解析。
- **三層校勘（`v0.3.0`）**：
  - 第 1 層解析器 v4：修復 `mฤ/Ṣt/guîn/ke͘ 5` 等 OCR 異體符號與停用詞截斷，音節錯配由 `2,408` 降至 `1,187`（**-50.7%**）。
  - 第 2 層音字互證：寫入 `23` 條高頻鐵證規則（如 `噌/voi→噲`、`扐/ng→魚`、`皿/hied→血`、`田/mang→吂`）。
  - 第 3 層上下文搶救＋低頻審校：經程式化防幻覺核驗後寫入 `1,787` 條 `entry_patch`（`corrections.tsv`），殘缺標記 `dmg` 由 `337` 降至 **`152`**（**-54.9%**；義項 `109`、口語例句 `42`、文言書證 `1`）。
- **原書忠實保留與參考中譯**：每條詞義與例句均同時保存 `hpp`（擴展客拼）與 `r`（原書拼寫，如 `fag7` / `Fâc`、`bod7 mung5` / `pōt moúng`），釋義保留 1926 年法語原文 `g`，並另附全量繁體中文參考譯文 `gZh`（`33,328` 詞頭、`37,482` 義項、`17,279` 口語例句、`3,318` 文言書證全覆蓋，簡體殘留 `0`、法語殘留 `0`、書目標籤洩漏 `0`）。

## `maciver1926` 概要

- **字頭與子條目**：自正文 1,216 頁解析 `13,427` 條字頭（有效漢字 `12,155`）、`34,390` 條子條目（漢字口語 `28,819`、純拼音口語 `5,185`、雙拼拆條 `629`、折行拼接 `1,829`）；`do.` 還原 `1,777` 條。匯出 `33,281` 詞頭（單字 `9,869` + 多字詞 `23,412`）、`39,149` 義項、`16,274` 例詞／例句。
- **紀氏注音 → 擴展客拼（H++）三層轉換**：依原書 p. viii 調類規則（陰平無號 `1`、陽平 `^` `2`、上聲 `´` `3`、去聲 `` ` `` `5`、陰入無號 `7`、陽入 `´` `8`）及 `1926綜合.tsv` → `core_chars` 梅縣 → MacIver 本書帶調單讀字頭三層校準，保留 `ny-→ngi-` 與 `zh/ch/sh` 對立，並修正 `Kwui/Khwui/Ngwui` 雙 `u` 與缺調 `i` 送氣對偶補調（如 `佢 Khi→ki2`）。全庫 `117,822 / 117,822`（**100.00%**）音節通過 `@hakkacl/hakka` 解析。
- **三層校勘與 v0.2.0 修復**：共寫入 `1,012` 條經程式化核驗的補丁（`char_syl_ocr` `35`、`hw_char_patch` `290` 含官方勘誤 `7` 條及 PDF 600 DPI 查實修復 `52` 條如 `佢 Shù→侸`、`任 Sù→仕`、`刺 Lát→剌`、`慣 Khwùi→憒`、`旋 Phi→旇`、`楮 Chi→榰`、`著 Shi→蓍`、`entry_patch` `687` 含 `dsh` 上下文搶救 `214` 條如 `哥鳥→𪃿` 與低頻審校 `278` 組）；補回 `誰`、`歸/龜/鬼/貴/桂/季`、`歡/苦/褲/換` 等 `265` 條字頭，清除 `ex.h` 中 `191` 條 OCR 非漢字殘留（`l美→佳美`、`講l話→講假話`、`l錢→價錢`、`l伙→傢伙`），`badSenseH=0`、`pipe_senses=0`、`pipe_ex=0`，與 OpenHakka 105k 詞表重合升至 `8,994`。
- **原書忠實保留與參考中譯**：保留 1926 年英文原文 `g` 逐位元組不變，並另附全量繁體中文參考譯文 `gZh`（`33,281` 詞頭、`39,149` 義項、`16,274` 例詞全覆蓋；`dmg` 義項 `17`、例詞 `6`；OpenCC 復核無簡體殘留、英文殘留 `0`、豎線殘留 `0`）。

## 數據格式與轉換規範

欄位定義、文言出處標記、異讀格式與雷氏拼寫對應表見 [`docs/schema.md`](docs/schema.md)。

## 重建方式

```bash
python3 scripts/parse_rey1926.py \
  --md /path/to/rey1926.md \
  --unihan /path/to/Unihan_IRGSources.txt \
  --tsv1926 /path/to/1926綜合.tsv \
  --core-chars /path/to/core_chars.json \
  --out-dir data/rey1926
```

## 授權

- **程式碼與解析腳本（`scripts/`）**：[MIT License](LICENSE)。
- **數據集（`data/`）**：原書文本已屬公有領域；本庫之數位化、結構化切分、Unihan 校勘、Hakka Pinyin Plus (H++) 轉換與繁體中文參考譯文（`gZh`）整理成果以 [CC BY 4.0](LICENSE-DATA) 釋出，使用時請標示本庫名稱及原書出處。
- **HakkaCL 姊妹專案**：[`OpenHakka-web`](https://github.com/HakkaCL/OpenHakka-web)（客家話開放詞典）、[`HakkaAtlas`](https://github.com/HakkaCL/HakkaAtlas)（客家方言數字地圖集）、[`Hakka-Char-Tables`](https://github.com/HakkaCL/Hakka-Char-Tables)（客家話字音表）、[`Hakka-Word-Tables`](https://github.com/HakkaCL/Hakka-Word-Tables)（客家話詞音表）、[`Hakka-CLDF`](https://github.com/HakkaCL/Hakka-CLDF)（229 點方言比較數據集）、[`hakka`](https://github.com/HakkaCL/hakka)（多語言計算語言學庫）。

## 參考文獻

- Rey, Charles. *Dictionnaire Chinois-Français dialecte Hac-ka, précédé de quelques notions et exercices sur les tons*. Hong Kong: Imprimerie de la Société des Missions-Étrangères, 1926.
- MacIver, D. *A Chinese-English Dictionary: Hakka-Dialect as Spoken in Kwang-Tung Province*, revised and rearranged by M. C. MacKenzie. Shanghai: Presbyterian Mission Press, 1926.
