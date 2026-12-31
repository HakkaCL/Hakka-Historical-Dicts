# 資料格式與音標轉換規範

## 1. 單書發佈檔格式（`data/<src>/<src>.json.gz`）

每個來源打包為單一 UTF-8 `gzip -9` JSON 檔案，頂層結構如下：

```json
{
  "source": "rey1926",
  "version": "0.2.0",
  "entries": {
    "發夢": [
      {
        "r": "fât ou pôt moing",
        "hpp": "fad7 mung5 / bod7 mung5",
        "g": "réver, faire un songe.",
        "gZh": "做夢，作夢。",
        "l": "fr",
        "p": 606
      }
    ]
  }
}
```

### 欄位定義

#### 義項（`sense`）

| 欄位 | 型別 | 說明 |
|---|---|---|
| `r` | `string` | 原書注音原文（如 `Fâc`、`Móung, Móú`、`fât ou pôt moing`） |
| `hpp` | `string?` | 對應之擴展客拼（H++）；多讀或異讀以 `" / "` 分隔 |
| `g` | `string` | 原書釋義原文 |
| `gZh` | `string?` | 據原書外文譯出之繁體中文參考釋義（原書原文 `g` 保持不變） |
| `dmg` | `boolean?` | 原書該條釋義嚴重殘缺、無法辨識時設為 `true` |
| `l` | `"fr" \| "en"` | 原書釋義語種 |
| `p` | `number?` | 原書頁碼 |
| `xr` | `string[]?` | 參見交叉引用（如 `["Fât"]`） |
| `ex` | `subentry[]?` | 口語例詞與例句（最多 6 條） |
| `litEx` | `subentry[]?` | 文言書證（最多 4 條） |
| `litCount` | `number?` | 該字頭下完整文言書證總數 |

#### 例句 / 書證（`subentry`）

| 欄位 | 型別 | 說明 |
|---|---|---|
| `h` | `string` | 原書漢字原文（`|` 已展開為字頭） |
| `r` | `string` | 原書注音原文 |
| `hpp` | `string?` | 對應之擴展客拼（H++） |
| `g` | `string` | 原書釋義原文 |
| `gZh` | `string?` | 據原書外文譯出之繁體中文參考釋義 |
| `dmg` | `boolean?` | 原書該條例句／書證嚴重殘缺、無法辨識時設為 `true` |
| `c` | `string[]?` | 出處縮寫（如 `["V. S."]`、`["Pr."]`） |

### 多書匯流

`OpenHakka-web` 構建時依 `title` 將多部來源合併為 256 個 FNV-1a 懶加載分片（`hist_lex/x000..x255.json`）：

```json
{
  "發夢": {
    "title": "發夢",
    "sources": [
      { "src": "rey1926", "senses": [ ... ] },
      { "src": "maciver1926", "senses": [ ... ] }
    ]
  }
}
```

新增 `maciver1926`、`schaank1897` 時僅需產出同格式檔案並加入來源清單即可，無須修改前端渲染元件。

## 2. 雷氏注音（1926）→ 擴展客拼（H++）轉換規則

### 聲母

| 雷氏拼寫 | H++ | 說明 |
|---|---|---|
| `p'` / `p` | `p` / `b` | 送氣清塞 / 不送氣清塞 |
| `t'` / `t` | `t` / `d` | 送氣清塞 / 不送氣清塞 |
| `k'` / `k` | `k` / `g` | 送氣清塞 / 不送氣清塞 |
| `tch'` / `t'ch` / `t'j` | `ch` | 舌葉送氣塞擦音 `[tʃʰ]` |
| `tch` / `tj` | `zh` | 舌葉不送氣塞擦音 `[tʃ]` |
| `ch` | `sh` | 舌葉擦音 `[ʃ]` |
| `ts'` / `t's` | `c` | 齒齦送氣塞擦音 `[tsʰ]` |
| `ts` / `tz` | `z` | 齒齦不送氣塞擦音 `[ts]` |
| `gn` | `ngi` | 齦腭鼻音 `[ȵ]`（後接 `i` 不重複） |
| `y` / `j` | 零聲母 + `i` | 齊齒介音 |
| `w` | `v` | 唇齒濁擦音 |

### 韻母與韻尾

- 舌尖元音：`tje → zhii`、`tche / tch'e → chii`、`che → shii`、`tze → zii`、`tse / ts'e → cii`、`se → sii`
- 主要韻母：`eou → eu`、`iou → iu`、`ou → u`、`ouon → on`（`v-` 後）或 `uon`、`oua → ua`、`oe → oi`、`ao → au`
- 常見字體辨識形變：`oing → ung`、`oin → un`、詞尾 `nn → n`、`mǧ / mğ / mg → m`
- 塞音韻尾：`-c / -k → -g`、`-p → -b`、`-t → -d`

### 六調變音符（嘉應州調值參考：`44 / 11 / 31 / 52 / 1 / 5`）

- **舒聲**：長音符 `ā` / 波浪符 `ã` / 無標記 → `1`（陰平）；揚抑符 `â` → `2`（陽平）；抑音符 `à` → `3`（上聲）；銳音符 `á` → `5`（去聲）。
- **入聲（`-b/-d/-g`）**：揚抑符 `â` / 反短音符 `ȃ` / 長音符 `ā` / 無標記 → `7`（陰入）；抑揚符 `ǎ` / 短音符 `ă` / 銳音符 `á` / 分音符 `ä` / 抑音符 `à` → `8`（陽入）。

## 3. 紀氏注音（MacIver 1926）→ 擴展客拼（H++）轉換規則

### 聲母與韻尾

- 送氣區分：`ph/p → p/b`、`th/t → t/d`、`kh/k → k/g`、`chh/ch → ch/zh`、`tsh·ths/ts → c/z`、`sh → sh`、`s → s`。
- 鼻音與半元音：`ny → ngi`（後接 `i` 不重複，如 `nyák → ngiag8`）、`ngw/kw/khw → ngu/gu/ku`、`y → 零聲母 + i`。
- 舌尖元音：`tsṳ/tsz → zii`、`tshṳ/tshz → cii`、`sṳ/sz → sii`、`chṳ/chz → zhii`、`chhṳ/chhz → chii`、`shṳ/shz → shii`。
- 塞音韻尾：`-p → -b`、`-t → -d`、`-k → -g`。

### 六調變音符（原書 p. viii：`Fu, Fû, Fá, Fù, Fúk, Fuk`）

- **舒聲**：無標記 → `1`（陰平）；揚抑符 `^` → `2`（陽平）；銳音符 `´` → `3`（上聲）；抑音符 `` ` `` → `5`（去聲）。（與雷氏上／去調符號相反。）
- **入聲（`-b/-d/-g`）**：無標記 → `7`（陰入）；銳音符 `´`／垂線／抑音符／揚抑符 → `8`（陽入）。
- **方言區域縮寫（原書 p. vii）**：`K.` = Ka-yin-chu（嘉應州）、`F.` = Fui-chu-fu（惠州府）、`C.` = Ch'au-chu-fu（潮州府）。

## 4. 校勘補丁與待校勘清單（`corrections.tsv` / `ocr_issues.jsonl.gz`）

- **`corrections.tsv`**：以確定性規則與三層審校驗證後產出的可追溯校勘表（UTF-8 TSV，欄位：`kind\tkey\tfield\tfrom_val\tto_val\tpattern\tnote`）：
  - `char_syl_ocr`：僅在漢字數與音節數精確對齊且該音節符合 `pattern` 正則時替換高頻 OCR 錯字（如 `噌/voi→噲`、`扐/ng→魚`、`皿/hied→血`、`田/mang→吂`、`傅/chon→傳`、`品/hi→器`）。
  - `hw_char_patch`：依原始 Markdown 行號（如 `L396`）在解析期替換單字字頭 OCR 誤字或官方勘誤（如 `鴨↔狎`、`御/啣→銜`），並連動修正該字頭下所有 `|` / `丨` 展開。
  - `entry_patch`：依 `title|sense_idx|sub_kind|sub_idx` 鍵位套用經原始 OCR Markdown 或字音表程式化核驗之 `h`/`r`/`g` 修復（複詞 `sense.h` 變更時安全重鍵移動並重算 `hpp`）。
- **`ocr_issues.jsonl.gz`**：保留所有未通過 Unihan `kRSUnicode` 精確核對的字頭（`missing_char`、`radical_mismatch`、`stroke_off_by_1`），每行附原頁碼、部首筆畫與按聲母／韻尾／元音／`1926綜合.tsv` 收錄度排序的前 5 個候選正字，供後續人工覆核。
