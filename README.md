# cpbl-pbp-audit

[![tests](https://github.com/kuotunyu/cpbl-pbp-audit/actions/workflows/tests.yml/badge.svg)](https://github.com/kuotunyu/cpbl-pbp-audit/actions/workflows/tests.yml) [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25436986.svg)](https://doi.org/10.5281/zenodo.25436986)

在自己的電腦上，檢查 [rebas.tw 中華職棒開放資料](https://github.com/rebas-tw/rebas.tw-open-data)的逐球、打席、成績表與比分是否前後一致。
不連網、不需要任何套件，也**不附任何資料**：請自行下載開放資料的壓縮檔。

*English summary: offline consistency checks for the rebas.tw CPBL open play-by-play data
(pitch counts, box scores, line scores, base-out continuity, home runs). No data included; no
dependencies. Output carries no player names. See [English summary](#english-summary).*

## 安裝與使用

需要 Python 3.10 以上。開放資料的壓縮檔請到 rebas.tw 開放資料的 [Releases](https://github.com/rebas-tw/rebas.tw-open-data/releases) 下載。

```
pip install git+https://github.com/kuotunyu/cpbl-pbp-audit
python -m cpbpaudit CPBL-2025-OpenData.zip CPBL-2026-OpenData.zip --out flags.csv --summary summary.json
```

安裝後也可以直接執行 `cpbpaudit`，參數相同。目前只在例行賽的壓縮檔上驗證過；挑戰賽與台灣大賽的壓縮檔應可讀取，但尚未驗證。

輸出的 `flags.csv` 一列是一筆旗標，欄位有：季、場次序號、日期、球隊、檢查類別（`check`）、旗標（`flag`）、局、上下半局、該半局第幾個打席、球員 ID、說明（`detail`，含該打席的逐球結果代碼）、是否可解釋（`explained`）與原因（`reason`）。**不含球員姓名**，但球員 ID 可以透過開放資料對回本人。`summary.json` 只記檔名，不記完整路徑。
也可以在程式裡逐場呼叫：

```python
from cpbpaudit import load_games, audit, check_pa
games, report = load_games(["CPBL-2025-OpenData.zip"])
rows, summary = audit(games)
```

## 檢查什麼

| 檢查 | 函式 | 旗標 |
|---|---|---|
| 球數 | `check_pa(pa)` | `count_field`、`after_terminal`、`walk_short`、`strikeout_short`、`inplay_not_last`、`unknown_code`；`called_pitch` 是提示 |
| 成績表 | `check_box(game)` | 打者與投手成績表各欄和打席清單的加總不同、打席中出現但成績表沒有的球員、同一球員重複列、全隊用球數和投球事件數不同 |
| 各局比分 | `check_linescore(game)` | 各局比分累計和打席紀錄的比分不同 |
| 局面延續 | `check_continuity(game)` | 同半局相鄰兩個打席的出局數、壘包、比分接不上 |
| 全壘打 | `check_home_runs(game)` | 全壘打後壘上仍有跑者，或記錄的得分少於應得分數 |

完整規則見 [SPEC.md](SPEC.md)。

## 使用這份資料前要知道的慣例

這些都不是錯誤，但不知道的話很容易誤判：

- **打席的 `outs`、`bases` 與起始比分，是打席中盜壘、牽制、暴投等事件發生之後的狀態**，不是打席剛開始時的狀態。拿前一個打席的結束狀態來比，會看到大量「接不上」，多半就是這個原因。
- **打席的 `balls`、`strikes` 是最後一球投出前的球數。** 觸身球（多數）、故意四壞與沒有完成的打席，則是全部投球之後的球數。
- **有些球沒有記在 `pitchCodes` 裡**，推測是裁定球（例如投球計時違規）：疑似裁定好球多半有一個 `NO_PITCH` 事件，疑似裁定壞球大多沒有任何事件。出現「三壞保送」或「兩好三振」時，先看有沒有 `called_pitch` 提示。
- **2024 年起，突破僵局制多半以一筆 `result` 空白的打席佔位**（結束時壘上無人，下一個打席二壘有人）；少數半局直接從二壘有人的打席開始。
- **成績表欄位與打席結果的對應**：BB 含故意四壞；SH 含 `SH_E`、`SH_FC`；SF 含 `SF_E`；GIDP 含 `GIDP_E`。
- **每個壓縮檔同時有單場檔和整季彙總檔，兩者內容相同**；`load_games` 只讀單場檔，並略過重複的場次。
- 局面延續的不一致大多可以由上述時點慣例、全壘打後壘包或突破僵局佔位解釋，工具會把它們標成 `explained` 並寫出原因（`runner_event`、`hr_end_bases`、`tiebreak_placeholder`）。

## 在 2023–2026 四季資料上的結果

使用 2026 年取得的例行賽壓縮檔：1,380 場、105,224 筆打席紀錄（其中 643 筆 `result` 空白，例如突破僵局佔位與未完成的打席）。開放資料日後若有更正，結果可能不同。

- **全部 1,342 支全壘打，打席結束後的壘包狀態都記成一壘有人**（`endBases` 為 1），應為壘上無人。若以這個結束狀態計算 RE24，結果會偏高。已在 [rebas-tw/rebas.tw-open-data#3](https://github.com/rebas-tw/rebas.tw-open-data/issues/3) 回報。
- 除此之外，未能解釋的旗標約 450 筆，分布在約 430 個位置（同一個打席可能同時有兩種旗標），以局面接不上（約 330 筆）和球數相關（約 90 筆）為主，其餘是成績表、各局比分與全壘打得分。局面接不上的壘包不一致，多半出現在失誤（`E`）、野手選擇（`FC`）或三振之後，下一個打席的壘包和前一個打席記錄的結束狀態不同，例如前一個打席結束記成一壘有人，下一個打席開始卻是二壘有人。

**旗標代表資料前後不一致，需要人工確認，不代表哪一方一定有錯。**

上述結果使用 [rebas.tw Open Data](https://github.com/rebas-tw/rebas.tw-open-data)，依 [ODC Attribution License](https://opendatacommons.org/licenses/by/1.0/) 授權。

## English summary

`cpbpaudit` reads the per-game JSON files inside the rebas.tw CPBL open-data zip files and
flags records that disagree with each other: the count field against the pitch codes, box
scores against the plate appearance lists, the line score against the plate appearance scores,
outs/bases/score from one plate appearance to the next, and home runs. On the 2023–2026 data
(1,380 games), every one of the 1,342 home runs is recorded with a runner on first afterwards,
which would inflate RE24 computed from these end states. Flags are for human review; the CSV
output contains no player names (player ids can still be matched back to players through the
open data).

## 回報問題

- 工具本身的錯誤或誤報：請在本 repo 開 issue，附上 `flags.csv` 中的對應列即可（不含姓名）。
- 資料本身的錯誤：請依 rebas.tw 開放資料 README 的說明，到 [他們的 issue](https://github.com/rebas-tw/rebas.tw-open-data/issues) 回報。

## 引用

若這個工具對你的工作有幫助，請引用 Zenodo 上的封存版本：[doi.org/10.5281/zenodo.25436986](https://doi.org/10.5281/zenodo.25436986)（涵蓋所有版本；每個版本另有自己的 DOI）。`CITATION.cff` 提供相同的資訊。

## 授權與資料聲明

- 程式碼以 [MIT License](LICENSE) 釋出，只涵蓋原創程式與合成測試資料，不授予任何第三方資料的權利。測試中的球員、球隊名稱都是虛構的。
- **本工具不含、也不散布任何 rebas.tw 或中華職棒的資料。** rebas.tw 開放資料以 [ODC-By 1.0](https://opendatacommons.org/licenses/by/1.0/) 授權；若你公開使用以它產生的結果，請依授權標註，例如：
  > Contains information from [rebas.tw Open Data](https://github.com/rebas-tw/rebas.tw-open-data), which is made available under the [ODC Attribution License](https://opendatacommons.org/licenses/by/1.0/).
- 本工具是獨立、非官方的專案，與中華職業棒球大聯盟（CPBL）、各球團及野球革命（rebas.tw）沒有任何隸屬、合作或背書關係。所有商標屬於其所有人。
- 不提供任何擔保。
