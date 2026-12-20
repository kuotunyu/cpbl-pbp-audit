# cpbpaudit 規格

輸入是 rebas.tw 開放資料的單場 JSON（dict）。所有函式都是純函式，不連網、不寫檔（CLI 除外）。

## 欄位（與 rebas schema 相同，以下只列會用到的）
- 單場：`seasonId`（字串，例如 `"CPBL-2023-sk"`）、`seq`（整數）、`date`（字串）、`awayTeam`、`homeTeam`、`awayScores`、`homeScores`（各局得分清單，元素是字串，例如 `["0","2","X"]`；不是 ASCII 數字的元素當作 0 分，該局仍照常比較）、`awayPAList`、`homePAList`（該隊進攻的打席清單）、`awayBatterBox`、`homeBatterBox`、`awayPitcherBox`、`homePitcherBox`（該隊自己的球員）。
- 打席：`inning`（整數）、`batterName`、`pitcherName`、`pitchCodes`（字串清單）、`events`、`result`（字串）、`balls`、`strikes`（整數，打席紀錄的球數欄位）、`outs`、`bases`、`endOuts`、`endBases`（整數；bases 是位元：1 一壘、2 二壘、4 三壘）、`awayScores`、`homeScores`、`endAwayScores`、`endHomeScores`（**打席層**的這四個是整數比分，和單場的各局清單同名但意義不同）、`RBI`（整數）。
  **時點慣例**：打席的 `outs`、`bases` 與起始比分，是打席中較早事件（最後一個事件之前，例如盜壘、牽制、暴投）發生之後的狀態，不是打席剛開始時的狀態。
- 事件：`type`（`PITCH`、`NO_PITCH`、`SUB`、`BASE` 等）、`isBall`、`isStrike`、`runners`（清單，可能為空或缺少）。跑者：`type`（`PA` 是打者本人，其他如 `ADVANCE`、`SB`、`CS`）、`scored`、`isOut`（布林）。
- 成績表列：`playerId`、`playerName`，以及下列統計欄位（整數）；投手表另有 `NP`。
- 輸入中缺少的欄位視為：清單 → 空清單，整數 → 0，字串 → 空字串；清單中不是 dict 的元素略過。成績表缺少某個統計欄位時也當作 0 比較。

## 資料讀取
- `load_games(paths)`：依序讀取每個 zip。類型為 list 的彙總檔一律略過；含有 `awayPAList` 或 `homePAList` 的 dict 才算一場；無法解析的項目（例如資料夾項目）與其他 dict 收集到 `skipped`。以 `seasonId`、`seq`、`date`、`awayTeam`、`homeTeam`（都轉成字串）去重，只保留第一次出現的那一場，重複的列在 `duplicates`。
  回傳 `(games, report)`；report 包含 `files`、`games`、`skipped`、`duplicates`，其中只寫檔名，不寫完整路徑。

## 球數重建
- `replay(codes)`：codes 是 pitchCodes 清單。回傳 `(rows, final)`，rows 中每一列是 `(code, balls_before, strikes_before)`，final 是 `(balls, strikes)`。
  規則：`B` 是壞球；`S`、`SW`、`FT`、`FOUL_BUNT`、`TRY_BUNT` 一律加一好球；`F` 只在兩好球之前加一好球；`H`、`BUNT` 是擊出，不改變球數。不認得的代碼讓整個函式丟出 `ValueError`。

## 打席層檢查
`check_pa(pa)` 回傳旗標清單（可能為空）。pitchCodes 含不認得的代碼時，只回傳 `["unknown_code"]`。
- `count_field`：`(pa["balls"], pa["strikes"])` 既不等於最後一球投出前的球數；而且當 result 為 `HBP`、`IBB`、`IH` 或空字串時，也不等於全部投球之後的球數。pitchCodes 為空時，與 `(0, 0)` 比較。例外：result 為 `uBB`、全部投球後正好三壞，且欄位等於全部投球後的球數時不輸出（第四個壞球沒有代碼，只以 `walk_short` 回報一次）。
- `after_terminal`：最後一球之前，球數已達四壞或三好，或已出現 `H`、`BUNT`。
- `walk_short`：result 為 `uBB`，但全部投球之後壞球數少於 4。
- `strikeout_short`：result 為 `SO`，但全部投球之後好球數少於 3。
- `inplay_not_last`：result 屬於擊出類（`1B 2B 3B HR H GO FO E FC GIDP GIDP_E SF SF_E SH SH_E SH_FC TP`），但最後一個代碼不是 `H` 或 `BUNT`（pitchCodes 為空時不輸出）。
- `called_pitch`：events 中有 `NO_PITCH` 事件，且其 isBall 或 isStrike 為 true。這不是錯誤，是提示：`walk_short`、`strikeout_short`、`count_field` 可能因此出現。

## 成績表檢查
`check_box(game)` 回傳清單，每一項是 `{"side", "table", "playerId", "field", "box", "derived"}`，table 為 `batter`、`pitcher` 或 `team`：
- 打者成績表（BatterBox）與該隊打席清單比較，打席以 `batterName` 對應 `playerName`；輸出只放 playerId。
  - PA = result 不為空字串的打席數；H = `1B 2B 3B HR H`；HR；SO；BB = `uBB`＋`IBB`；IBB；HBP；SF = `SF`＋`SF_E`；SH = `SH`＋`SH_E`＋`SH_FC`；GIDP = `GIDP`＋`GIDP_E`；RBI = 打席 RBI 加總。
- 投手成績表（PitcherBox）與對方打席清單比較，以 `pitcherName` 對應：BF（= result 不為空字串的打席數）、H、HR、SO、BB、IBB、HB（= `HBP`）。
- 打席清單中出現、但成績表沒有同名列的球員：`field` 為 `missing_row`，playerId 為 None，`box` 為 0，`derived` 為該球員的打席數。
- 依 playerName 對應時，同名的列各自與同一組打席比較。同一張成績表中，同一個 playerId（不為 None 或空字串）出現兩次以上：`field` 為 `duplicate_row`，`box` 為出現次數，`derived` 為 1。
- 全隊用球數：一方投手成績表 NP 合計，與對方打席清單中 PITCH 事件總數比較；不相等時輸出 `table` 為 `team`、`field` 為 `NP` 的一項，playerId 為 None。

## 比分檢查
`check_linescore(game)`：對每一隊、每一局 i，計算各局比分（`awayScores`／`homeScores` 清單）累計到第 i 局的總和，和 inning ≤ i 的所有打席中，該隊 end 比分的最大值比較；不相等就輸出 `{"side", "inning", "linescore_cum", "pa_end_max"}`。

## 局面延續檢查
`check_continuity(game)`：對同一隊打席清單中，同一局、前一打席 endOuts < 3 的每一對相鄰打席 (a, b)：
- 比較 `b.outs` 與 `a.endOuts`、`b.bases` 與 `a.endBases`，以及雙方的起始比分與 `a` 的 end 比分。
- 每個不一致輸出 `{"side", "index"（a 的位置）, "field", "end", "next", "explained", "reason"}`；field 為 `outs`、`bases`、`awayScores` 或 `homeScores`。
- 依下列順序判斷，第一個符合的就是 `reason`，`explained` 為 true：
  1. `hr_end_bases`：field 為 bases，且 a 的 result 為 `HR`。
  2. `tiebreak_placeholder`：field 為 bases，a 的 result 為空字串、a.endBases 為 0、b.bases 為 2，且局數 ≥ 10。
  3. `runner_event`：令 E 為 b 的較早事件（最後一個事件之前）中、type 不是 `PA` 的跑者。field 為 bases 且 E 不為空；field 為 outs 且 E 中有 `isOut` 為 true；field 為比分且 E 中有 `scored` 為 true。b 最後一個事件中的跑者描述的是 b 本身的結果，換人（`SUB`）事件也不會改變局面，兩者都不算。
- 其他情況 `explained` 為 false。

## 全壘打檢查
`check_home_runs(game)`：每支全壘打輸出 `{"side", "index", "end_bases", "runs_recorded", "runs_min"}`。
- runs_recorded = 打擊方的 end 比分減去起始比分。
- runs_min = bases 的跑者數（位元 1 的個數）+ 1。依時點慣例，bases 已是較早事件之後的狀態，壘上跑者與打者都會因全壘打得分。
- 只有在 `end_bases != 0` 或 `runs_recorded < runs_min` 時才輸出。

## 彙總與 CLI
- `audit(games)`：對所有場次執行上述檢查，回傳 `(rows, summary)`。rows 是 dict 清單，鍵固定為：
  `season`（seasonId 第 6–9 字元，例如 "2023"）、`seq`、`date`、`away`、`home`（球隊名）、`check`（`pa`、`box`、`linescore`、`continuity`、`home_run`）、`flag`（check_pa 的旗標名、box 的 field、continuity 的 field，linescore 為 `cumulative`，home_run 為 `end_bases` 或 `runs`；一個 home_run 結果兩者都成立時輸出兩列）、`inning`、`half`（`top` 表示客隊進攻、`bottom` 表示主隊進攻；box 檢查為空字串）、`pa_in_half`（該半局第幾個打席，從 1 起算，result 為空的紀錄也算；box 與 linescore 為空字串）、`player_id`（只有 box 有，其他為空字串）、`detail`（字串，數值說明，不得含姓名）、`explained`（布林）、`reason`（字串）。
  不得含任何球員姓名。pa_in_half 對 continuity 指的是 b（後一個打席）。`called_pitch` 是提示，explained 為 true、reason 為 `hint`；其他 check_pa 旗標 explained 為 false。
  summary 至少包含：`games`、`plate_appearances`、`by_flag`（`"check/flag"` → 筆數）、`unexplained`（explained 為 false 的筆數）、`schema`（缺少 PAList 的場數與缺少必要鍵的打席數），經由 CLI 時另有 `load` 鍵，內容是 load_games 的 report。
- `python -m cpbpaudit 檔案.zip [...] --out flags.csv [--summary summary.json]`：CSV 用 UTF-8、欄位順序同上；成功結束碼 0，並在標準輸出印出一行摘要；找不到檔案、無法讀取 zip、沒有任何場次或任何打席、無法寫出輸出時，結束碼 2，簡短錯誤訊息寫到標準錯誤（不印 traceback）。
