# 客家話歷史辭書資料集（Hakka Historical Dictionaries）

公有領域客家歷史辭書的結構化資料集，收錄原書讀音、擴展客拼（H++）轉換、原書釋義與例句，以及待校勘索引。資料採統一 JSON 結構，便於與 [OpenHakka](https://openhakka.com) 及各類客家語言學研究工具整合，並支援多部歷史辭書並行匯流。

## 收錄清單

| 代碼 | 書目 | 年代 | 方言 | 條目數 | 檔案 | 狀態 |
|---|---|---:|---|---:|---|---|
| `rey1926` | 雷卻利（Ch. Rey）《客法大辭典》(*Dictionnaire Chinois-Français dialecte Hac-ka*) | 1926 | 嘉應州 | 33,342 | [`data/rey1926/rey1926.json.gz`](data/rey1926/rey1926.json.gz) | 已收錄 |
| `maciver1926` | 紀多納（D. MacIver）《客英大詞典》(*A Chinese-English Dictionary: Hakka-Dialect*) | 1926 | 嘉應州 | — | — | 規劃中 |
| `schaank1897` | S. H. Schaank《陸豐方言》(*Het Loeh-Foeng-Dialect*) | 1897 | 陸豐 | — | — | 規劃中 |

## 目錄結構

```text
data/
  rey1926/
    rey1926.json.gz      # 結構化詞條（33,342 詞頭：單字 6,111 + 多字口語複詞 27,231）
    ocr_issues.jsonl.gz  # Unihan 康熙部首/筆畫自動檢出的待校勘字頭與候選正字
    stats.json           # 數量、校驗與轉換準確率統計
docs/
  schema.md              # 資料格式規範與雷氏注音 → H++ 轉換規則
scripts/
  parse_rey1926.py       # 確定性解析與 H++ 轉換腳本
```

## `rey1926` 概要

- **字頭與子條目**：自正文 1,417 頁解析 `8,987` 條字頭、`50,440` 條子條目（口語 `46,642` / 文言 `3,798`）；經 Unihan `kRSUnicode` 驗證後匯出信任字頭 `7,072` 條（含 `ok` 6,412、`stroke±1` 466、唯一聲韻部首復原 `recovered_unique` 276）。
- **雷氏注音 → H++ 雙層轉換**：
  1. **規則層**：聲母、韻母、入聲韻尾與六調變音符號確定性轉換，保留嘉應州 `zh/ch/sh` 與 `z/c/s` 對立。
  2. **詞典校準層**：以 `1926綜合.tsv` 與梅縣音表進行單字級校驗與聲調對齊（不翻轉字頭送氣）。
  - 單讀音 `ok` 字頭校驗（`n=4,377`）：純規則聲韻準確率 **94.2%**、純規則含調 **79.1%**、雙層校準含調 **94.3%**。
  - 全庫 `161,827 / 161,827`（**100.00%**）音節通過 `@hakkacl/hakka`（`meixian`）解析。
- **原書忠實保留**：每條詞義與例句均同時保存 `hpp`（擴展客拼）與 `r`（原書拼寫，如 `fag7` / `Fâc`、`bod7 mung5` / `pōt moúng`），釋義保留法語原文。

## 資料格式與轉換規範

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

- **原書與結構化資料（`data/`）**：原書已屬公有領域；本庫所做之數位化、結構化與音標對位貢獻以 [CC0 1.0](LICENSE) 釋出。
- **程式碼與解析腳本（`scripts/`）**：[MIT License](LICENSE)。

## 參考文獻

- Rey, Charles. *Dictionnaire Chinois-Français dialecte Hac-ka, précédé de quelques notions et exercices sur les tons*. Hong Kong: Imprimerie de la Société des Missions-Étrangères, 1926.
