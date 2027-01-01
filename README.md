# 客家話歷史辭書數據集｜Hakka-Historical-Dicts

公有領域客家話歷史辭書的結構化數據集。每部辭書打包為單一 `gzip` JSON 檔案，同時保留**原書注音**與**擴展客拼（H++）**轉換、**外文釋義原文**與**繁體中文參考譯文**，並附例詞、例句與文獻出處，供 [`OpenHakka`](https://openhakka.com) 線上查詢及歷史客語比較研究使用。欄位定義與音標轉換規則見 [`docs/schema.md`](docs/schema.md)。

## 收錄清單

| 代碼 | 書目 | 年代 | 方言 | 語言 | 詞頭數 | 單字 / 複詞 | 義項 / 例詞 | 數據檔 | 狀態 |
|---|---|---:|---|---|---:|---:|---:|---|---|
| `rey1926` | 雷卻利（Ch. Rey）《客法大辭典》 | 1926 | 嘉應州 | 法語 | 33,298 | 6,111 / 27,187 | 37,466 / 17,273 | [`data/rey1926/rey1926.json.gz`](data/rey1926/rey1926.json.gz) | 已收錄（v0.5.0） |
| `maciver1926` | 紀多納（D. MacIver）《客英大辭典》 | 1926 | 嘉應州 | 英語 | 33,289 | 9,879 / 23,410 | 39,167 / 16,275 | [`data/maciver1926/maciver1926.json.gz`](data/maciver1926/maciver1926.json.gz) | 已收錄（v0.4.0） |
| `schaank1897` | S. H. Schaank《陸豐方言》 | 1897 | 陸豐 | 荷語 | — | — | — | — | 規劃中 |

> 兩部已收錄辭書合計 **66,587** 個詞頭條目（`OpenHakka` 按詞頭匯流後覆蓋 **51,918** 個獨立詞頭）。`rey1926` 另附文言書證 **3,318** 條。

## 各書特點

- **雷卻利《客法大辭典》（1926 · 嘉應州）**
  - 巴黎外方傳教會雷卻利神父增訂第二版（正文 1,417 頁），大量收錄 20 世紀初嘉應州日常口語、俗語及教會與國文文言書證（`V.S.`、`Pr.`、`I.J.`、`Cat.`、`L.` 等）。
  - 同時保留雷氏法式拼寫 `r`（如 `Fâc`、`pōt moúng`）與擴展客拼 `hpp`（保留嘉應州 `zh/ch/sh` 與 `z/c/s` 對立）；法語原文 `g` 完整留存，並附繁體中文參考譯文 `gZh`。
- **紀多納《客英大辭典》（1926 · 嘉應州）**
  - 英國長老會紀多納初編、瑪堅繡（M. C. MacKenzie）歷時十年增訂重排（正文 1,216 頁），以嘉應州音為字頭主音，口語例詞兼采嘉應（`K.`）、惠州（`F.`）、潮州（`C.`）三系客語用法。
  - 同時保留原書記音 `r`（如 `Fat`、`Thêu`、`Kwùi`，區分 `ny-` 與舌尖元音 `ṳ`）與擴展客拼 `hpp`；英文原文 `g` 完整留存，並附繁體中文參考譯文 `gZh`。

## 數據結構與快速讀取

每個來源目錄（`data/<src>/`）包含四個檔案：

- `<src>.json.gz`：主數據包（頂層為 `source`、`version`、`entries`，按漢字詞頭索引，每條含 `r`、`hpp`、`g`、`gZh`、`l`、`p` 及可選之 `ex`、`litEx`、`dmg`）。
- `corrections.tsv`：可追溯校勘表，供重建與社群審校對照。
- `ocr_issues.jsonl.gz`：尚待人工覆核的缺字／疑難字頭索引。
- `stats.json`：收錄規模、音標轉換率與譯文統計摘要。

```python
import gzip, json

with gzip.open("data/maciver1926/maciver1926.json.gz", "rt", encoding="utf-8") as f:
    bundle = json.load(f)

for sense in bundle["entries"]["佢"]:
    print(sense["hpp"], sense["r"], "→", sense["gZh"])
```

詳細欄位規範、雷氏與紀氏調符對照表見 [`docs/schema.md`](docs/schema.md)；解析、轉換與校勘腳本位於 [`scripts/`](scripts/)。

## 授權

- **原書文本**：兩部 1926 年原書均已屬公有領域（Public Domain）。
- **數據集（`data/`）**：結構化切分、校勘、擴展客拼（H++）轉換與繁體中文參考譯文（`gZh`）以 [CC BY 4.0](LICENSE-DATA) 釋出，使用時請標示本庫名稱及對應原書出處。
- **程式碼（`scripts/`）**：[MIT License](LICENSE)。
- **姊妹專案**：[`OpenHakka-web`](https://github.com/HakkaCL/OpenHakka-web)（客家話開放詞典）、[`HakkaAtlas`](https://github.com/HakkaCL/HakkaAtlas)（客家方言數字地圖集）、[`Hakka-Char-Tables`](https://github.com/HakkaCL/Hakka-Char-Tables)（客家話字音表）、[`Hakka-Word-Tables`](https://github.com/HakkaCL/Hakka-Word-Tables)（客家話詞音表）、[`Hakka-CLDF`](https://github.com/HakkaCL/Hakka-CLDF)（229 點方言比較數據集）、[`hakka`](https://github.com/HakkaCL/hakka)（多語言計算語言學庫）。

## 版本與發布

各部辭書各自維護內容版本（`rey1926` v0.5.0、`maciver1926` v0.4.0，見上表）。GitHub Release 是日期快照，不是任何一部辭書的版本；目前快照為 [`snapshot-2027.01.01`](https://github.com/HakkaCL/Hakka-Historical-Dicts/releases/tag/snapshot-2027.01.01)，包含上述兩個內容版本。每次快照的版本對照、條目數與 SHA-256 見 [`VERSIONS.json`](VERSIONS.json)。日後只有改動文獻才提升該文獻的內容版本，未改動文獻沿用原版本，新內容則納入新的快照。

## 引用

本庫（snapshot 2027.01.01，內含 `rey1926` v0.5.0、`maciver1926` v0.4.0）：

> HakkaCL Contributors. (2027). *Hakka Historical Dicts* (Snapshot 2027.01.01; rey1926 v0.5.0, maciver1926 v0.4.0) [Data set]. https://github.com/HakkaCL/Hakka-Historical-Dicts

引用單一辭書時，請保留原書書目，並一併標明本庫對應的內容版本與發布快照；例如：

> Rey, Charles. (1926). *Dictionnaire Chinois-Français dialecte Hac-ka, précédé de quelques notions et exercices sur les tons* (HakkaCL structured dataset, rey1926 v0.5.0; Hakka Historical Dicts snapshot 2027.01.01). Imprimerie de la Société des Missions-Étrangères. https://github.com/HakkaCL/Hakka-Historical-Dicts

原書書目：

- Rey, Charles. *Dictionnaire Chinois-Français dialecte Hac-ka, précédé de quelques notions et exercices sur les tons*. Hong Kong: Imprimerie de la Société des Missions-Étrangères, 1926.
- MacIver, D. *A Chinese-English Dictionary: Hakka-Dialect as Spoken in Kwang-Tung Province*, revised and rearranged by M. C. MacKenzie. Shanghai: Presbyterian Mission Press, 1926.
