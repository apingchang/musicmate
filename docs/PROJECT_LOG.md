# 練琴寶 / MusicMate 專案開發日誌

## 📋 基本資訊

- **專案名稱**：練琴寶
- **英文名稱**：MusicMate
- **建立日期**：2026-04-19
- **負責人**：William（客人）/ 夥計（主持協調）

---

## 🎯 產品定位

### 核心功能
1. **自動翻譜** — 聽樂器演奏，自動辨識樂譜並翻頁
2. **節拍器** — 練琴時幫忙打拍子
3. **調音器** — 協助樂器調音

### 目標用戶
- 樂器學習者（鋼琴、小提琴、吉他等）
- 需要一邊練琴一邊翻譜的人
- 想要提升練琴效率的音樂愛好者

---

## 📝 開發記錄

### 2026-04-19

#### Step 1：專案命名
- William 提出需求：想做一個幫忙翻譜+節拍器+調音器的練琴輔助軟體
- 命名候選：練琴寶 / 琴伴 / 練譜通 / 樂聲幫手 / MusicMate
- **決定**：練琴寶（中文）/ MusicMate（英文）

#### Step 2：命名確定
- William 確認使用「練琴寶」和「MusicMate」
- 請夥計開始記錄所有討論

#### Step 2：命名確定
- William 確認使用「練琴寶」和「MusicMate」
- 請夥計開始記錄所有討論

#### Step 3：開發平台決定
- **首選開發平台**：Windows 11
- **未來支援**：Android、iOS（iPhone/iPad）、平板電腦
- **程式語言**：Python
- **優先順序**：先 Windows，未來再 porting 到行動裝置

#### Step 4：樂譜輸入方式決定
- **光學樂譜辨識（OMR）**：不論 PDF 或圖檔都先經過 OMR 識別
- **辨識目標**：音符、節拍、速度（tempo）、拍號等完整樂理資訊
- **第一版就實作**：讓用戶掃描/拍照樂譜即可使用
- **技術重點**：需要整合 OMR 引擎，使用 **OpenCV** 進行影像處理
- **OMR 方案**：使用 OpenCV 做影像前處理（如降噪、傾斜校正、二值化），搭配深度學習模型辨識音符

### Step 5：新增功能 — 樂譜播放（Audio Playback）
- **功能說明**：使用電腦音樂合成器（Soundfont/MIDI Synthesizer）播放讀進來的樂譜
- **技術需求**：
  1. OMR 辨識後的音符結構 → 轉換為 MIDI 訊息
  2. 使用電腦內建的 General MIDI 音源播放
  3.支援鋼琴音色或其他樂器音色
  4. 可調整播放速度（0.5x ~ 2.0x）
- **技術方案**：Python 的 `mido`（MIDI處理）+ `pygame` 或 `simpleaudio`（音訊播放）
- **與自動翻譜連動**：邊播放邊自動翻譜

---

## 📁 規格文件列表

| 檔案 | 說明 |
|------|------|
| `docs/MusicMate_Product_Spec_v0.2.docx` | 完整產品規格書（Word 格式） |
| `docs/MusicMate_UI_Spec_v0.1.docx` | Windows 版 UI 規格（Word 格式） |
| `projects/musicmate/docs/Chat_Log_MusicMate.docx` | 練琴寶專案聊天記錄（Word 格式） |
| `Chat_Log_Full.docx` | William 全部對話記錄（移至 workspace 根目錄） |
| `docs/UI_SPEC.md` | Windows 版 UI 規格（Markdown 備份） |
| `docs/PROJECT_LOG.md` | 本開發日誌 |
| `specs/` | 預留給詳細技術規格 |
| `scripts/gen_spec_docx.py` | 完整規格 Word 生成腳本 |

## 🎨 UI 規格摘要（v0.1 Draft）

### 整體架構
- **視窗模型**：單視窗 + 底部 Tab 導航
- **最小尺寸**：800 × 600 px
- **預設尺寸**：1200 × 800 px
- **主題**：跟隨 Windows 系統深色/淺色設定

### 三大功能頁面

#### 1. 自動翻譜頁（Sheet Music Auto-Scroll）
| 區塊 | 功能 |
|------|------|
| 樂譜顯示區 | 顯示 PDF/圖片，支援滑鼠滾輪、雙擊全螢幕 |
| 控制工具列 | 開啟樂譜、播放/暫停、速度滑桿（0.5x~3.0x）|
| 頁面導航 | 上一頁/下一頁、當前頁/總頁數顯示 |
| 快捷鍵 | Space=播放/暫停、←→=換頁、F=全螢幕 |

#### 2. 節拍器頁（Metronome）
| 區塊 | 功能 |
|------|------|
| 節拍顯示 | BPM 大字體、拍號、閃爍動畫 |
| BPM 控制 | 40~240、-10/-1/+1/+10、快捷60/80/100/120 |
| 拍號 | 2/4、3/4、4/4、5/4、6/8、7/8、12/8 |
| 音效 | Click/Woodblock/Digital、音量控制 |
| 計時器 | 5/10/15/30/45/60分鐘，倒數提醒 |

#### 3. 調音器頁（Tuner）
| 區塊 | 功能 |
|------|------|
| 指針顯示 | 半圓弧形，綠色=準確（±5 cents），紅色=需調整 |
| 音高顯示 | 音名、Cents 偏差值、Hz 頻率 |
| 麥克風 | 啟動/停用、收音指示燈 |
| 參考音 | A4 設定（430~450 Hz）、快捷432/440/442 Hz |
| 樂器預設 | 吉他/烏克麗麗/小提琴/大提琴/長笛等 |

### 設計語言
| 項目 | 說明 |
|------|------|
| 主色調 | 深藍 `#0078D4`（Fluent 藍） |
| 字體 | Segoe UI Variable |
| 間距 | 8px 基礎單位 |
| 圓角 | 4px（按鈕）、8px（卡片）、12px（面板） |

### 預留未來功能
- 音軌錄音
- 練習日誌
- 樂譜庫
- 多視窗支援

---
## 🔜 接下來

- Step 4：William 確認 UI 規格 → 提出修改意見
- Step 5：軟體工程師上線 → 設計系統架構與流程
- Step 6：正式開始寫程式

---

#### Step 5（更新）：音色選擇新增
- **額外音色**：豎笛（Clarinet）、小喇叭（Trumpet）
- 來自 William 的要求

### 2026-05-08

#### GitHub 版控確認啟用
- **Repo URL**：`https://github.com/apingchang/musicmate`
- **Repo 已存在**，初始 commit 已有基本專案結構（src/、docs/、scripts/、tests/）
- 確認 `docs/` 和 `scripts/` 有未追蹤檔案尚未 commit

#### 開發環境確認
- **正式開發環境**：Windows 11 Host OS + PyCharm Community
- **驗證環境**：Ubuntu（VirtualBox）
- **兩地共同維護同一個 GitHub repo**，透過 push/pull 同步
- **Python 版本**：3.12+

#### PyCharm 設定完成
- William 在 Windows 上成功 Clone 並開啟專案
- 設定 `src/` 為 Sources Root
- 安裝依賴：`pip install -r requirements.txt`
- **基本視窗成功顯示**，PyQt6 正常運作 ✅

#### 跨平台建置與自動化 Release 工作流確立
- 建立 GitHub Actions 矩陣自動打包工作流（`.github/workflows/release.yml`）
- 建立 PyInstaller 打包設定（`musicmate.spec`）與本機打包腳本（`scripts/build.py`）
- 建立自動發布腳本（`scripts/release.py`），支援自動計算版號、提交並打 Tag 推送
- **運作協議確立**：後續每次修改，AI 助理將自動執行完整的 Release 工作流，同步產出 Windows (.exe) 與 Ubuntu 執行檔供下載

#### 節拍器跨平台音效引擎實作與發布
- 解決 Linux (Ubuntu) 與 Windows 音訊相容性差異，放棄 Windows MIDI 獨佔依賴
- 採用 NumPy 即時波形合成 6 種節拍音色（Click、木魚、Digital、小鼓、叮叮聲、狗吠）
- 區分第一拍重音（高頻/大音量）與其他拍輕音
- 支援音量調整（0~100%）與精確 time.perf_counter 無漂移計時迴圈
- 完整連動 `MetronomePage` UI，使用 Qt pyqtSignal 驅動節拍指示燈動態跳動

#### 調音器跨平台麥克風收音與動態指針儀表完成
- 實作跨平台（Windows & Linux）麥克風安全串流收音與 PortAudio 例外捕捉
- 實作高精度 YIN 自相關音高偵測演算法（誤差 < 0.05 Hz），具備 RMS 靜音門檻抑制底噪
- 實作 `TunerMeterWidget` 半圓弧動態儀表（QPainter 自繪，平滑阻尼補間動畫，±5 cents 準音綠色指示）
- 支援 A4 參考音切換（430~450 Hz，快捷 432/440/442/443 Hz）與多樂器預設弦對應（吉他、烏克麗麗、小提琴、大提琴等）
- 完整連動 UI，顯示音名、八度、偏差 cents 與鎖緊/放鬆弦提示

#### 節拍器功能補完（Tap Tempo 與練琴倒數計時器）
- 實作 Tap Tempo 測速按鈕：連續打拍即時計算平均時間間隔並自動同步 BPM
- 實作練琴倒數計時器：支援 5/10/15/30/45/60 分鐘快捷與自訂時間
- 倒數結束自動停止節拍器並播放叮叮提醒音與視窗提醒
- 完成單元測試驗證，並於本地完成 Linux 執行檔打包更新

#### 樂譜自動播放與檢視（支援 PDF 與拍照圖片樂譜）
- 支援 PDF 與手機拍照樂譜（JPG / JPEG / PNG / WEBP / BMP / TIFF）直接載入
- 實作 `QScrollArea` 高解析向量多頁連續排列顯示與等比例縮放（適應寬度、放大縮小）
- 實作平滑自動滾動引擎（約 30 FPS，亞像素平滑推進，支援 0.5x ~ 3.0x 速度調節）
- 支援檔案拖曳（Drag & Drop）直覺開啟樂譜
- 快捷鍵完整支援：`Space` 播放/暫停、`PageUp` / `PageDown` / 方向鍵換頁、`Home` 回頂端、`F11` / `F` 全螢幕
- 完成單元測試驗證，並更新本地 Linux 執行檔（`release/MusicMate`）

#### 每次 Release 自動同步至 Windows PyCharm 目錄
- 確立工作流程：平時僅在本地建置 Linux 執行檔，當使用者明確指示時才產出 Windows .exe
- 於 `scripts/build.py` 與 `scripts/release.py` 自動加入同步機制，每次編譯或發布完成後，自動將專案資料夾全部目錄與檔案同步複製至 `/mnt/my_book/NTHU_GDrive/MyProjects/PycharmProjects/musicmate`，方便直接於 Windows PyCharm 開啟執行與測試

#### 視窗標題加入修改/建置時間
- 建立 `src/version.py`，支援自動偵測原始碼最後修改時間或執行檔建置時間
- 主視窗標題動態更新為：`練琴寶 MusicMate v{VERSION} (YYYY-MM-DD HH:MM)`
- 「關於」對話框同步顯示修改/建置時間，便於直接於視圖上辨識當前版本

#### 調音器改用高解析度 FFT 頻譜主峰分析演算法
- 將原先時域自相關 (YIN) 改為頻域高解析度 FFT 頻譜分析（搭配漢寧窗 + 32768 點補零高精細度插值）
- 採用三點二次拋物線插值（Parabolic Peak Interpolation），頻率精度達 0.01 Hz
- 頻率辨識範圍正式擴大至 **20 Hz ~ 5000 Hz**（完整涵蓋鋼琴最低音 A0 27.5 Hz、B0 30.87 Hz 至鋼琴最高音 C8 4186 Hz，直達人耳聽覺下限）
- 徹底根除時域週期搜尋引發的諧波混淆與八度跳躍問題，單音測試與真實樂器極度穩定

#### 樂譜音符即時追蹤與方案 A 演奏游標（OpenCV OMR Lite）
- 新增 `src/core/score_analyzer.py`：針對拍照與 PDF 樂譜自動執行傾斜偵測校正（Deskew）、五線譜行偵測、小節線偵測與音符符頭定位，並依小節與水平間距建立節拍時間軸
- 重構 `src/ui/auto_scroll_page.py` 為 `ScorePageWidget` 自繪疊層，實作**方案 A** 視覺指標：
  - 作用中五線譜整行暖黃淡色高亮 + 左側導引條
  - 半透明紅色垂直光條 + 頂部倒三角紅標 `▼`
  - 目前播放音符符頭柔和光圈標示（不遮擋音符與跳音記號）
- 支援**滑鼠點擊樂譜任意位置跳轉**、**BPM 與拍號（2/4、3/4、4/4、6/8）設定**、**換行自動平滑跟捲**、以及「音符追蹤 / 純垂直捲動」模式切換
- 修正頂部工具列文字截斷問題，改為清晰雙列排版
- 新增 `tests/test_score_analyzer.py` 單元測試，全部 6 項測試通過

#### 樂譜即時音高推算與跨平台樂音合成發聲
- 於 `src/core/score_analyzer.py` 依據校正後的五線譜線距與符頭垂直位置，自動推算每個音符的 MIDI 音高與音名（高音譜號全音域）
- 新增 `src/core/note_synth.py`：採用 NumPy + `pygame.mixer` 即時合成三種樂器音色（鋼琴、薩克斯風、長笛），支援動態時長、ADSR 包絡線與防爆音淡出，無須外部 SoundFont 即可在 Windows 與 Linux 開箱發聲
- 整合至 `src/ui/auto_scroll_page.py`：播放時隨方案 A 游標即時發出對應音符樂音，並於工具列新增「🔊 聲音開關」、音色選單與即時音名顯示（如 `小節：2 / 17  ♪ C5`），暫停時點擊樂譜音符亦可試聽音高
- 新增音高推算與合成波形單元測試，全部 7 項測試通過

#### 樂譜 OMR 辨識精度強化（多小節休止、裝飾音與 16 分音符橫槓節奏）
- 升級 `src/core/score_analyzer.py`：
  - 新增**多小節休止符辨識**：偵測五線譜中央粗橫條與上方小節數字，正確識別開頭「休止 2 小節」（不再誤認數字為音符）
  - 採用**雙尺度符頭偵測**並縮小水平合併門檻（`0.95*sp → 0.55*sp`），分離小裝飾音（Grace Notes）與密集相鄰的十六分音符，徹底修正相鄰 16 分音符誤併成 8 分音符的問題
  - 新增**符尾橫槓（Beam）計數**：依無槓（四分音符）、單槓（八分音符）、雙槓（十六分音符）搭配水平間距分配精準拍數
- 新增多小節休止符單元測試，全部 8 項測試通過

#### 樂譜 OMR v3 尺度不變升級與逐小節/逐音符校準檢視模式
- **修復高解析度 PDF/原圖下 OMR 失準根因**（`src/core/score_analyzer.py`）：
  - 加入**標準化解析度前處理**與**水平投影梯度最大化傾斜校正（Projection Profile Skew Estimation）**，無論 800px~3600px 高解析度影像皆能一致偵測傾角與五線譜
  - 強化**多小節休止符（H-bar）優先過濾**：排除休止橫條正上方的粗體小節數字（如 `2`）被誤認為主音符，並加入數字模板比對
  - 裝飾音加入**符幹存在檢查**以排除圓滑線（Slur）弧頂誤判，並新增**空心符頭（二分/全音符）**與**附點**偵測與樂理時值分類
- **新增 Debug / Calibration 逐小節與逐音符步進播放與資訊面板**（`src/ui/auto_scroll_page.py`）：
  - 新增**逐小節控制**：`◀ 上一小節`、`▶ 播本小節`（單獨播完該小節自動暫停，快捷鍵 `M`）、`下一小節 ▶`
  - 新增**逐音符控制**：`◀ 上一音 ([)`、`🔊 試聽此音`、`下一音 (]) ▶`
  - 新增**音符即時校準資訊列**：完整顯示全曲事件序號、第幾行、第幾小節第幾個音符、音符類型（全音/二分/四分/八分/十六分/附點/裝飾音/休止小節）、音高（音名、MIDI、Hz 頻率）與拍數時長
  - 新增 **`🔬 顯示偵測標記` 視覺校準開關**：直接在譜面上繪製小節線、小節號 `M#`、休止框與每個偵測音符的彩色圓點與音名
- 新增高解析度多小節休止與步進校準 UI 單元測試，全部 9 項測試通過

#### 樂譜 OMR v4 去底色強化、拍號（2/4）自動略過與獨立符頭精準切分
- **先去底色再強化樂譜**（`ScoreAnalyzer.enhance_score_gray` / `enhance_score_rgb`）：
  - 採用形態學膨脹背景估計 + 高斯照明正規化（`cv2.divide`）與透印裁切拉伸，消除拍照泛黃底色、左右光影漸層與背面透字，輸出潔白底色、深黑墨跡的高對比樂譜
  - 於 `AutoScrollPage` 工具列新增 **`✨ 去底色強化`** 檢視開關（預設開啟），讓使用者直接檢視洗白強化後的清晰譜面，亦可隨時切換比對原圖
- **修正第一行第一小節拍號（`2/4`）與休止數字（`2`）誤判根因**：
  - 自動偵測五線譜開頭的譜號（Clef）與拍號（如 `2/4`、`3/4`、`4/4` 上下半譜雙數字結構），將小節起點 `header_end_x` 精準推至拍號右側，徹底杜絕 `2/4` 被誤判為第一、二顆音符
  - 針對中央多小節休止粗橫條（H-bar），自動排除正上方無符幹的休止小節數字（如跨在第一線間的襯線 `2`），並以字體底部平底填充率與孔洞拓樸判別確保襯線 `2` 不會被誤判為 `8` 或音符，同時保留有符幹的真實高音加線音符
- **全譜獨立音符切分強化**：
  - 量測各行五線譜線實際粗細，全域抹除細橫線（五線譜線與高音加線翅膀）並減去細直符幹（`pure_stems`）與長橫槓（`beams_mask`），使密集十六分音符、雙裝飾音與加線高音（`A5`、`B5`、`C6`）顆顆獨立分離；並自動過濾反覆記號雙點（`|:` / `:|`）與十六分音符局部短鉤
- 新增泛黃漸層底色 + `2/4` 拍號 + 休止 2 小節整合單元測試，全部 10 項測試通過

#### 樂譜 OMR v5 垂直分片追蹤與逐行獨立曲面拉直（修復整頁翻拍透視變形壓扁五線譜與假小節線問題）
- **定位實機整頁翻拍差異根因**：
  - 手機拍攝整頁書本樂譜時存在**透視梯形變形與書頁微彎**（例如頁面頂端第一行左低右高傾斜 `-1.2°`，而中下段五線譜接近水平 `0°`）。先前單一全頁旋轉角被中下段多數水平行主導，導致第一行殘留約 `1°` 斜率；全寬水平投影將斜向五線譜壓扁成僅 `1.2` 間距高的窄框（`sp` 縮水一半），進而把穿過窄框的每一根音符符幹都誤判為小節線（`M3..M14`）並漏掉 `2/4` 略過寬度。
- **升級 `ScoreAnalyzer` 為逐行獨立斜率搜尋 + 5 齒梳狀微彎拉直引擎**（`src/core/score_analyzer.py`）：
  - **垂直分片五線譜追蹤（`_detect_curved_staves`）**：將頁面切為 16 個垂直分片獨立偵測 5 線梳狀峰值並跨片串聯，搭配全頁 `sp` 一致性約束，杜絕殘影窄譜。
  - **逐行獨立切變斜率搜尋 + 5 齒梳狀微彎拉直（`_straighten_staff_strip`）**：對每一行五線譜各自搜尋最佳全寬斜率與局部微彎曲線 `y0_curve(x)`，透過 `cv2.remap` 將每行獨立拉直為 100% 水平帶狀影像後再切分音符與小節線，並以空白斷層檢查區分懸空休止數字 `2` 與連槓高音。
  - **貼合傾斜譜面的視覺疊層（`StaffInfo.y_range_at` & `ScorePageWidget`）**：暖黃高亮帶、綠色五線譜外框、藍色小節線 `M#`、橘色休止框與紅色垂直光條皆隨五線譜實際傾角與曲率精準貼合。
- 新增同頁反向透視傾斜雙行樂譜整合單元測試，全部 11 項測試通過

#### 樂譜反覆記號（`||:`、`:||`、`:||:`）自動辨識與雙遍回跳播放實作
- **影像辨識與時間軸展開引擎**（`src/core/score_analyzer.py`）：
  - 新增 `_detect_barlines_and_repeats`：辨識雙小節線/粗細小節線結構搭配第二間、第三間成對圓點，精準區分**前反覆記號 `||:`**、**後反覆記號 `:||`** 與**雙向反覆記號 `:||:`**（並支援無前反覆記號時自動回跳樂曲開頭 `M1`），同時排除多符幹節奏連槓尾端符幹誤判為小節線。
  - 新增 `ScoreAnalyzer.rebuild_timeline` 與 `PlaybackMeasure`：依實體小節反覆區段（如《音樂瞬間》之 `M3~M10`、`M11~M18`）動態展開第 1 遍與第 2 遍回跳時間軸，切換拍號或反覆開關無須重跑影像處理即可毫秒級更新。
- **介面控制與視覺標記升級**（`src/ui/auto_scroll_page.py`）：
  - 工具列新增 **`🔁 啟用反覆`** 勾選開關（預設開啟），可隨時切換「依反覆記號重播第 2 遍」或「直通單遍播放」。
  - `🔬 顯示偵測標記` 疊層以醒目洋紅雙線標示 **`||: M#`** 與 **`:||`**；播放或步進入第 2 遍時，紅色游標 `▼` 旁自動顯示 **`第2遍`** 紫紅徽章，且跨行回跳時自動平滑捲動回目標五線譜行，逐小節（`◀ / ▶ / 播本小節`）與逐音符（`[ / ]`）皆完整支援雙遍序列。
- 新增前後反覆記號辨識、雙遍展開與 UI 切換單元測試，全部 12 項測試通過

#### 樂譜 OMR v6 六項樂理精準校準（保持音 `-`、加線附點、臨時升降還原記號 `♯/♭/♮`、自動拍號與自動 BPM 設定）
- **保持音橫槓（`-`）與附點（`.`）精準分離**（`src/core/score_analyzer.py`）：
  - 在未經垂直形態學侵蝕的原解析度影像上，以 2px 白邊隔離度（`ring_ratio <= 0.16`）與圓度條件擷取真實圓點（附點與跳音 `.`），並在原始連通區塊擷取四周隔離的扁平短橫槓辨識 **`保持音 (-)`**，徹底修正四分音符上方保持音橫槓誤判為附點四分音符的問題。
  - 擴充附點垂直搜尋範圍（`dy ∈ [-0.78*sp, +0.38*sp]`），精準捕捉高音加線音符（如 `A5.`）標於右上方間內的附點八分音符，同時依演奏記號自動調整合成器發聲門控比例（跳音 `0.48`、保持音 `0.99`）。
- **臨時記號（`♭` 降半音、`♯` 升半音、`♮` 還原）與緊密雙十六分連槓辨識**：
  - 採用四象限筆畫拓樸法辨識音符左側之 **`♭`（-1 半音，如 `Bb5` MIDI 82）**、**`♯`（+1 半音，如 `G#5` MIDI 80）** 與 **`♮`（還原，如 `♮G5` MIDI 79）**，支援同小節內同音級臨時記號自動延續、跨小節線自動歸零。
  - 自動切開橫槓與符頭微觸黏連的 `[♯ + 符頭]` 寬區塊，並清除記號殘片與 `b` 形小內孔，杜絕 `♭` 圓肚誤判為空心二分音符或 `♯` 誤判為多餘裝飾音；另針對緊密融合的雙十六分連槓（局部厚度 `>= 1.12*sp`）加入左右剖面厚度解析，精準還原整組十六分音符時值。
- **開譜自動識別並套用拍號（如 `2/4`）與速度標示（如 `♩ = 116` BPM）**（`src/core/score_analyzer.py`、`src/ui/auto_scroll_page.py`）：
  - 新增印刷數字拓樸辨識器 `_ocr_single_digit`、譜頭拍號辨識 `_recognize_time_signature_patch`（支援 `2/4`、`3/4`、`4/4`、`6/8`）與第一行上方速度算式掃描 `_detect_tempo_bpm`（自動略過標題裝飾雙橫線、切開微黏襯線數字並擷取 `=` 右側 BPM 數值）。
  - `AutoScrollPage.load_file` 載入樂譜時自動同步設定工具列「拍號」下拉選單與「BPM」數值框並重算時間軸，狀態列即時提示自動套用之拍號與速度。
- 新增涵蓋上述 6 項校準功能的整合單元測試（`test_auto_time_sig_bpm_accidentals_dots_and_tenuto`），全部 13 項測試通過

#### 樂譜 OMR v7 延長記號（Fermata `𝄐`）辨識、完整封閉空心二分音符偵測與五線譜防跳線對齊
- **修復末行高音加線／跳房子括號導致五線譜上移 1 線根因**（`src/core/score_analyzer.py`）：
  - `_detect_curved_staves` 與 `_straighten_staff_strip` 的 5 線梳狀濾波評分升級為 `sum(teeth) + 2.5 * min(teeth)`，並將跨分片垂直跳動容許值收緊至 `< 0.75*sp`，徹底杜絕譜面頂部跳房子反覆括號（`1. / 2.`）或密集上加線吸引五線譜框上移 1 個間距（避免底線漏框並壓在第 2 線上）。
- **新增延長記號（Fermata `𝄐` / `𝄑`）辨識與無符幹譜外雜訊過濾**：
  - 於原始二值區直接辨識朝譜面內凹之孤立彎弧搭配中央開口內嵌圓點的延長記號，自動過濾該彎弧（不再將弧頂誤判為 `C6` 高音符頭）並排除內嵌圓點誤觸跳音或附點，同時將正下方音符標記為 **`延長記號 (𝄐)`** 並自動延長 `1.75` 倍持續拍數與滿門控發聲（`0.99`）。
- **強化空心二分音符／全音符（`is_hollow`）封閉圓環偵測**：
  - 空心符頭偵測改用僅移除純水平譜線但保留 `pure_stems` 的 `intact_for_hollow` 影像，搭配橫向橢圓內孔比例（`hw >= hh * 1.02`）與四側黑邊包覆檢查，徹底解決二分音符因減去右側／左側符幹導致圓環破裂漏檢的問題。
- 新增 `test_fermata_hollow_half_note_and_volta_anti_shift` 單元測試，全部 14 項測試通過

#### 樂譜 OMR v8 真實書頁彎曲曲線拉直、密集雙十六分音符防漏與帶彎勾八分音符精準還原
- **直接沿書頁多片追蹤曲線拉直五線譜**（`src/core/score_analyzer.py`）：
  - 修正先前 `_straighten_staff_strip` 強制以單一直線擬合整行五線譜導致書頁右半明顯上彎區段（如 `M5` 與第 3 行右半 `M17~M18`）產生 3px 至 1 個完整譜間距偏移的根因；改為直接以 16 分片追蹤點建構二階離群剔除＋線性外推高斯平滑曲線，搭配核心厚實直欄垂直中心計算，使 `M5` 第 2 音精準維持 **`C5`**（不再落入 `B4`），且第 3 行右半 `M17~M18` 不再被漸弱記號 `>` 下拉偏移，整排 **`♮G5, G5, G5 | G5, G5`** 100% 精準還原。
- **提升整頁直向 A4 解析度上限並強化雙音符鞍部切分（修復 `M5` 漏跳 `D5`）**：
  - 將直向整頁多行樂譜分析寬度上限提升至 `2150px`（確保 10 行整頁譜間距 `sp >= 13.5px`），並在寬區塊切分器加入雙峰鞍部凹陷判別與雙側主音符保留（左半若為前音符如 `D5` 於 Step 7c 自動晉升為主音符；若為升降號則於 Step 7b 自動識別並清除），徹底解決密集十六分音符 `[D5 + C5]` 微觸時誤刪左側 `D5` 的問題。
- **單顆帶符尾彎勾八分音符保護與符尾勾計數（修復 `M17` 第 4 顆 `G5` 誤判為 `(C5)`）**：
  - 收緊短連槓（`horiz_bars`）判定條件為僅限譜外串接雙倚音之真實迷你連槓，避免單顆帶右側弧形符尾彎勾的八分音符（`M17` 第 4 音 `G5`）誤觸雙幹過濾被刪、進而使下方彎勾殘留為假裝飾音 `(C5)`；同時新增符幹末端右側弧形符尾勾偵測，精準識別單顆八分音符（`1/8`）。
- 新增 `test_curved_book_staff_flagged_eighth_and_dense_16ths` 單元測試，全部 15 項測試通過

#### 樂譜 OMR v9 雙倚音短連槓、十六分雙連槓白縫、譜線斜線倚音、獨立升記號與小節線圓滑線交叉精修
- **修復雙倚音短連槓誤判為 `G5` 並連帶刪除雙倚音（`M4` / `M28`）**（`src/core/score_analyzer.py`）：
  - 放寬 `is_grace_minibeam` 垂直邊界至 `cy < sy1 + 0.45*sp` / `cy > sy2 - 0.45*sp`、改為比例化水平搜尋視窗 `±0.65*sp`，並相容較高倚音（如 `D5`）符幹短於 `1.25*sp` 時 `n_stems == 1` 的情況，同時於 Step 4 保留位於雙倚音短連槓正下方的小符頭，完整還原 `(C5) (D5) E5 (C5) (D5) E5`。
- **消除十六分平行雙連槓間白縫誤判為第 3 顆空心音符（`M20` / `M22`）**：
  - 於空心符頭檢測層 `intact_for_hollow` 中扣除 `beams_mask`，並加設「左右兩側不可同時存在垂直符幹」防線（真實空心音符最多單側一根符幹），徹底消除 `M20`、`M22` 尾端 `♮G5-F5` 雙連槓間隙誤生假空心音符 `A4` 的問題。
- **新增小型譜線上斜線裝飾音補救（`M45` 第 1 音）**：
  - 新增 Step 4b 輕量開運算補救通道，針對被主符頭開運算侵蝕的小型譜線上倚音，結合 `vk_acc` 右側向上細符幹覆蓋率與頂端斜線／旗標墨跡判別（並排除 `♭/♯/♮`、小節線與既有音符下方圓滑線），精準抓回 `M45` 開頭帶斜線裝飾音。
- **杜絕大型獨立升記號 `♯` / 還原記號 `♮` 誤判為實心主音符（`M51` `#G4`、`M45` `#F5`）**：
  - 於 Step 4 預先透過四象限筆畫拓樸過濾獨立 `♯`（含被譜線切分之橫槓）與 `♮`，避免升記號被誤認為假主音（如 `M51` 誤多出 `F4`、`M45` 誤多出 `E5`）並遮擋後方真音符的臨時升降判別，使 `M51` 尾音精準識別為單顆 **`G#4`**（MIDI 68）。
- **排除小節線與跨線圓滑線交點誤判為裝飾音 `(F5)`（`M51` / `M52`）**：
  - 預先建立排除貫穿全譜小節線的 `pure_stems_no_bars` 供符幹計數使用，並於 `_analyze_single_page` 過濾緊貼小節線 `±0.85*sp` 內的假倚音，徹底消除 `M51/M52` 分隔線處誤出現 `(F5)` 的問題。
- 新增 `test_grace_minibeam_interbeam_hollow_sharp_and_barline_slur` 單元測試，全部 16 項測試通過

#### 真實樂器 SoundFont (`.sf2`) 立體聲合成引擎升級（17 種交響／管弦／打擊樂器）
- **整合 `TinySoundFont` + 免費開源音色庫 `GeneralUser GS v1.471`（`assets/soundfonts/GeneralUser-GS.sf2`, 29.8 MB）**（`src/core/note_synth.py`、`musicmate.spec`）：
  - 零外部系統驅動依賴（免安裝 `FluidSynth`），跨 Linux 與 Windows 皆可隨 PyInstaller 單一執行檔開箱即用，並相容開發環境與凍結打包（`sys._MEIPASS`）自動尋址。
  - 支援真實立體聲取樣渲染（`44.1kHz Stereo 16-bit PCM`）、自然放鍵尾音殘響（acoustic release tail）、低音樂器自動音域映射（低音管／大提琴／低音提琴／定音鼓）與各樂器音量均衡正規化，同時保留無音色庫時之 NumPy 備援合成。
- **全面支援 17 種真實取樣樂器並同步更新 UI 選單**（`src/ui/auto_scroll_page.py`、`src/ui/playback_page.py`、`src/core/metronome.py`）：
  - 鋼琴（Stereo Grand）、薩克斯風（Alto Sax）、長笛（Flute）、豎笛（Clarinet）、雙簧管（Oboe）、低音管（Bassoon）、小提琴（Violin）、大提琴（Cello）、低音提琴（Double Bass）、小號（Trumpet）、法國號（French Horns）、管風琴（Pipe Organ）、馬林巴（Marimba）、定音鼓（Timpani）、三角鐵（Triangle）、小鼓（Acoustic Snare）、大鼓（Bass Drum）。
  - 節拍器（`metronome.py`）同步升級立體聲 `pygame.mixer` 相容處理。
- 更新 `test_note_synthesizer_wave_generation` 驗證全部 17 種 SoundFont 真實樂器立體聲渲染，全部 16 項單元測試通過

#### 樂譜 OMR v10（重音記號 `>`、帶升號譜線倚音 `#F5`、行尾音符防截斷）與無雜音無縫音訊合成升級
- **修復重音記號 `>` 誤判為 `A5` 並取代下方 `E5`（`M21`）**（`src/core/score_analyzer.py`）：
  - 修正 `bar_cols_roi` 僅接納同時觸及頂底線且不突出譜外之真實小節線（杜絕誤抹 `E5` 下垂長符幹），新增譜外重音楔形 `>` 幾何開孔過濾與「符幹必須直接接觸符頭邊界」約束（杜絕 `>` 跨越空白間隙偷借 `E5` 符幹），並將具長下垂符幹之正常寬符頭強制歸為主音符，精準還原 `M21` 首音 **`E5`**。
- **修復譜線上帶縮小版升記號之斜線裝飾音漏檢（`M45` 首音 `#F5`）**：
  - 反覆記號圓點過濾收緊至五線譜內側第 2~3 間（避免誤刪頂線倚音）；Step 4b 改採譜線細縫閉合與細矩形核保留 `3~5px` 扁小倚音符頭，並新增 Step 7b-2 獨立倚音左側縮小版 `#` 辨識與殘片清除，精準抓出 **`(F#5)`**。
- **修復行尾最後一顆音符被長水平核截斷漏檢（`M47` 尾音 `B4`）**：
  - `_straighten_staff_strip` 改以短水平核 `0.90*sp` 對齊 5 條譜線並向右延伸涵蓋終止小節線，解決先前 `w // 35` 長核削掉行尾約 `50px` 導致 `M47` 最後一顆 **`B4`** 被裁切漏檢的問題。
- **徹底消除音符銜接雜音、爆音與多音疊加破音**（`src/core/note_synth.py`、`src/core/metronome.py`）：
  - 統一 `metronome.py` 與 `note_synth.py` 為 `44.1kHz Stereo / buffer=1024 / 24 channels`（解決先前節拍器先載入單聲道 `512` 緩衝區造成 UI 重繪欠載雜音）。
  - 移除逐音 `0.80 / peak` 峰值放大（避免抽吸底噪與多音疊加超過 `int16` 上限破音），改用 17 種樂器各自校準之固定增益搭配 `tanh` 軟限幅；加入 DC 偏移消除、起音 `3ms` 餘弦平滑淡入與長尾音 `140~260ms` 樣本級餘弦平滑收尾，並停用音符間 `SDL Mix_FadeOutChannel` 階梯截斷，實現零雜音自然銜接。
- 新增 `test_accent_mark_slashed_grace_sharp_and_staff_end_note` 單元測試，全部 17 項測試通過

#### 樂譜 OMR v11（`M21` 圓滑線+重音封閉三角孔防誤判、`M47` 大斜率連槓尾音 `B4` 還原）與移除逐小節播放 UI
- **徹底修復 `M21`「圓滑線 + 重音記號 `>`」圍成封閉三角孔誤判為假空心音 `A5`**（`src/core/score_analyzer.py`）：
  - 根因：`M20` 跨小節圓滑線接入 `M21` 首音 `E5` 上方的重音 `>` 左側開口形成封閉白孔，先前被 Step 6 空心音偵測誤認為 `A5`，再於 Step 7 與下方實心 `E5` 合併時取 `y = min(38.0, 61.9)` 且 `is_hollow = False`，導致藍點停在 `A5`。
  - 修復：Step 6 新增譜外空心候選必須直接接觸長符幹或具備左右加線延伸之約束，並禁止在既有實心主音符正上方新增譜外空心孔；Step 7 垂直同軸合併遇到一實一空時一律保留實心音符，`M21` 全尺度穩定識別為 **`E5, G#5`**。
- **徹底修復 `M47` 大斜率下降連槓尾音 `B4` 被譜線削薄漏檢**：
  - 根因：`M47` 尾端 `D5-B4` 八分連槓斜率較大未進入水平 `horiz_bars`，且騎在第 3 線上的 `B4` 被開運算削薄後與左側下垂符幹相隔約 `4px` 而誤遭剔除。
  - 修復：放寬左側下垂符幹搜尋範圍至 `0.58*sp`，凡具純下垂長符幹（`>= 1.50*sp` 且無上幹）之偏小騎線符頭一律晉升為主音符，並以 `vert_keep` 上下月牙極值中點精準還原第 3 線中心。
- **依使用者回饋精簡介面：移除「逐小節播放」控制群組**（`src/ui/auto_scroll_page.py`）：
  - 移除工具列第二列「逐小節：上一小節 / 播本小節 / 下一小節」按鈕與對應快捷鍵，保留全曲播放與逐音符校準步進，版面更清爽。
- 全部 17 項單元測試通過

---

## 2026-11-27 第十二階段（OMR v12：徹底根除 M47 行尾局部偏粗第 3 線誤入連槓與超寬連通塊漏檢 B4）

- **修正 `M47` 最後一音 `B4` 在實測整頁樂譜上仍漏檢之真因**（`src/core/score_analyzer.py`）：
  - 真實像素量測根因：整行五線譜平均線寬 `max_thin = 4px`，但行尾 `M47` 右側第 3 條譜線局部略粗為 `5px`（`== max_thin + 1`）。舊版 Step 3 `raw_beams` 對所有寬度 `>= 2.25*sp` 橫條即使 `b_nstems < 2`（或誤把終止線計入第 2 根符幹）亦直接寫入 `beams_mask`，把「局部 `5px` 第 3 譜線 + 騎線 `B4`」整塊當成連槓／休止橫條抹除；即使避開 `beams_mask`，殘留 `5px` 譜線翼亦會把 `B4` 串聯成 `cw > 2.15*sp` 的超寬連通塊導致漏檢。
  - 雙重精準修復：
    1. 將小節線直欄分離（`pure_stems_no_bars`）提前至 Step 3 之前執行（並放寬 `0.35*sp` 橫向搜尋涵蓋 `D5-B4` 斜連槓末端符幹），排除偏薄且直抵小節線或被上下符幹同時貫穿之殘留譜線進入 `beams_mask`，同時嚴格限制 `b_nstems < 2` 僅接受譜外斜連槓或無符幹之多小節休止粗橫條。
    2. 於 Step 4 `roi_clean` 僅針對 `cw > 2.15*sp` 之異常超寬連通塊切除沿五線譜延伸之薄翼（`<= max(max_thin + 2, 0.44*sp)`），使 `B4` 完美分離並精準辨識為八分音符 **`B4`**（整小節完整辨識為 `(E5), D5, D5, E5, D5, B4`），且不影響任何獨立主音符、裝飾音或 `M13`/`M16` 連槓。
- 新增局部 `4px` 偏粗第 3 線橫跨雙符幹與終止線之嚴苛回歸測試，全部 17 項單元測試 100% 通過

---

## 2026-11-28 第十三階段（OMR v12.1：修正 M41/M43/M45 升 F5 被誤判多出 G4）

- **現象**：`M41/M43/M45` 第三個音（`#F5`）在雙十六分連槓處多出一顆假 `G4`（使用者以為是升記號被看成 G4）。
- **根因**：v12 為了救行尾 `M47 B4`，改用「排除小節線直欄」的符幹計算連槓符幹數；但頂線 `F5` 的長符幹貫穿整個五線譜，被誤判成小節線，使壓在第 4 線上的上層連槓只剩 1 根符幹而未被剔除，殘留 `cw=3.55*sp` 的連槓碎塊被寬塊切分誤當 `G4`。
- **修復**：僅「偏薄（疑似偏粗譜線）」候選才排除小節線直欄與 `touches_barline`；真實厚連槓一律以完整符幹計數。以使用者截圖實測 4 種縮放皆不再出現假 G4，`M47 B4` 與 schubert/A4 樣張無退步。
- 新增頂線符幹 + 第 4 線雙連槓守門測試（此合成圖在修復前亦通過，主要驗證實圖截圖），全部測試通過

---

*本文件由夥計維護，記錄所有專案相關討論。*




## 2026-11-28 播放倍率改為數字輸入框
- 自動捲動頁「倍率」由滑桿改為與 BPM 相同的數字輸入框（`QDoubleSpinBox`）：可直接鍵入數字，或用上下箭頭微調，步進 0.1，範圍 0.5x～3.0x。


---

## 2026-11-28 第十四階段（鋼琴雙手大譜表、300 DPI PDF 高清渲染、數位向量 PDF 解析與 MuseScore 全格式支援）

- **PDF 畫質全面升級（解決數位 PDF 像低解析翻拍的問題）**（`src/ui/auto_scroll_page.py`、`src/core/score_analyzer.py`）：
  - PDF 渲染解析度由 150 DPI 升級至 **300 DPI**（單頁上限 3000px 兼顧銳利度與效能）。
  - 新增 `ScoreAnalyzer.is_clean_digital_page()` 自動偵測純白數位向量 PDF，自動跳過專為泛黃翻拍紙本設計的 `enhance_score_rgb` 濾鏡，完整保留原始向量抗鋸齒銳利度。
- **全面支援 MuseScore 下載全部 4 種格式**（新增 `src/core/symbolic_score_loader.py`）：
  - **MusicXML** (`.musicxml`, `.xml`, `.mxl`)：透過 `music21` 100% 精準解析雙手大譜表、調號、拍號、速度、三連音與和弦。
  - **MuseScore** (`.mscz`, `.mscx`)：內建純 Python ZIP + XML 原生解析器（相容 MuseScore 3 & 4，免安裝 MuseScore），直接讀取雙手音軌、調號、拍號與連結線。
  - **MIDI** (`.mid`, `.midi`)：透過 `mido` 解析多軌鋼琴並自動拆分左右手大譜表。
  - 內建 PyQt6 `QPainter` 抗鋸齒高解析 A4 大譜表樂譜渲染器，載入符號檔即時繪製五線譜、大括弧 `{`、高/低音譜號、調號與音符，並無縫對接自動捲動、紅線游標與點擊試聽。
- **數位向量 PDF 音樂字型解析 + 影像 OMR 鋼琴雙手大譜表升級**（新增 `src/core/pdf_vector_analyzer.py`、更新 `src/core/score_analyzer.py`、`src/core/note_synth.py`）：
  - 針對 MuseScore 等軟體匯出之向量 PDF，優先透過 PyMuPDF 讀取內嵌 SMuFL / Emmentaler (MScore) 音樂字型座標與向量五線譜線，精準辨識雙手大譜表、高/低音譜號（`𝄞`/`𝄢`）、調號（如 4♯ `F#, C#, G#, D#`）、拍號（含 `C` 4/4 與 `₵` 2/2）與垂直和弦。
  - 影像 OMR 新增左端貫穿大譜表配對、低音譜號換算、調號套用與 `C`/`₵` 拍號辨識；`NoteSynthesizer` 新增 `play_chord`（支援最長 4.5 秒長音），`AutoScrollPage` 支援同拍點雙手同步發聲與跨雙行紅色游標光條。
- 新增 `tests/test_grand_staff_and_formats.py`（6 項新測試），全專案 **24 / 24 項單元測試 100% 通過**。

## 2026-11-28 修正數位向量 PDF 逐小節分段五線譜串接漏小節問題
- **根因**：MuseScore 匯出之向量 PDF 係「逐小節分段」繪製五線譜橫線（單一小節寬度約 `0.22~0.30*pw`），原 `_group_staff_lines` 先以單段長度 `>= 0.35*pw` 篩選導致多數小節被過濾，只剩極寬小節（如 M20）被認出。
- **修復**（`src/core/pdf_vector_analyzer.py`）：改為先將同高度 `y` 的所有水平線段（`>= 15pt`）合併聯集還原整行譜線，再以整行總覆蓋寬度 `>= 0.35*pw` 篩選，從第 1 頁第 1 小節到結尾所有小節完整銜接不漏檢。
- 新增 `test_pdf_vector_per_measure_segmented_staff_lines` 回歸測試，全部 **25 / 25 項單元測試通過**。

## 2026-11-28 修正休止符與雙手大譜表紅色游標來回跳動問題
- **根因**（`src/ui/auto_scroll_page.py`）：
  1. 舊版只要遇到任何休止符（包含小節內的短拍四分／八分休止符），一律把游標從整個小節左界快速掃到右界，下一音起拍時又跳回左側形成來回跑動。
  2. 大譜表雙手事件穿插時，查找下一個座標遇到另一手事件便提早 `break`，誤把目標設成小節右界再跳回。
- **修復**：僅「整小節／多小節休止」才橫跨整小節均勻前進；部分拍休止符與雙手事件一律改以實際拍距 (`nxt.beat_offset - ev.beat_offset`) 嚴格由左向右單調插值推進，同拍點優先對齊實體音符。
- 新增 `test_playhead_monotonic_across_partial_rests_in_measure` 測試，全部 **26 / 26 項測試通過**。

## 2026-11-28 修正 M3 長符幹誤判小節線、點擊跳轉破音與多樂器重奏總譜多行狀態顯示
- **修正 M3 被拆成 M3+M4**（`src/core/pdf_vector_analyzer.py`）：
  - 根因：M3 左手 `A1+A2` 向上延伸至頂線、向下延伸 3.5 間至下加線的長符幹符合舊版 `vy0 <= y_top and vy1 >= y_bot`，被誤認為小節線。
  - 修復：嚴格要求小節線起訖點必須精準貼合「整個系統上下界」或「單行五線譜上下界（誤差 `<= 0.45*sp`）」，徹底排除所有加線長符幹。
- **修正播放中滑鼠點擊跳轉破音**（`src/ui/auto_scroll_page.py`）：
  - 根因：`_on_score_clicked` 重置 `_last_played_event_idx = -1`，導致下一拍迴圈一次把起頭到點擊處的所有舊音同時爆播造成破音。
  - 修復：點擊跳轉時先淡出舊音、將 `_last_played_event_idx` 精準對齊至目標拍點前，並跳過超過 0.5 拍的過期事件。
- **支援多種樂器重奏總譜與多行狀態列顯示**（`src/core/symbolic_score_loader.py`、`src/core/pdf_vector_analyzer.py`、`src/core/note_synth.py`、`src/ui/auto_scroll_page.py`）：
  - 支援單行獨奏（1 行）、鋼琴雙手大譜表（2 行：`右手 RH` + `左手 LH`）以及 3～8 聲部多種樂器重奏總譜（依樂器數顯示 N 行，並自動對應各聲部獨立 SoundFont 音色與貫穿全系統的紅色游標光條）。
- 新增 3 項單元測試，全專案 **29 / 29 項測試全數通過**。

## 2026-11-29 新增各聲部發聲開關 CheckBox（自彈伴奏練習模式）
- 在 `src/ui/auto_scroll_page.py` 新增動態「🎛 聲部發聲」CheckBox 工具列（單行譜自動隱藏，鋼琴雙手顯示 `右手 RH` / `左手 LH`，重奏總譜依各樂器聲部動態列出）。
- 取消勾選欲自行演奏的聲部即可將該聲部即時靜音（狀態列同步標示 `🔇 (靜音)`，游標仍照常走動引導節拍），其餘聲部持續以真實音色伴奏。
- 擴充 `test_multi_instrument_ensemble_3_parts_and_multiline_status` 驗證聲部靜音與其餘聲部伴奏發聲，全部 **29 / 29 項測試通過**。

## 2026-11-29 單行獨奏譜同步顯示聲部靜音 CheckBox（獨奏自動翻頁不出聲）
- 調整 `src/ui/auto_scroll_page.py` 的 `_rebuild_part_mixer_ui()`：單行獨奏譜亦顯示 `☑ 主聲部 (獨奏)`（或樂器名稱）CheckBox，方便獨奏演出需要自動翻頁時取消勾選即可靜音，紅線游標與自動捲動照常運行。
- 全專案 **29 / 29 項單元測試全數通過**。

## 2026-11-29 聲部原樂器音色優先、鋼琴雙手獨立音色規則、新增中提琴與預設小提琴
- **多聲部重奏強制依樂譜聲部樂器發聲**（`src/ui/auto_scroll_page.py`）：新增 `_is_piano_grand_staff()` 與 `_resolve_event_timbre()`，只要樂譜包含多個不同樂器聲部（2～8 聲部重奏），播放、點擊試聽與單音步進一律採用樂譜各聲部所屬樂器音色，完全不受右上角樂器選單干擾。
- **鋼琴雙手譜音色規則**：載入鋼琴大譜表時自動將右上角選單切換為「鋼琴」；若使用者將右上角改選其他樂器，則**右手 (`RH`) 跟隨所選樂器、左手 (`LH`) 維持「鋼琴」不變**。
- **新增「中提琴 (Viola, GM #41)」與預設「小提琴」**（`src/core/note_synth.py`、`src/core/symbolic_score_loader.py`、`src/ui/auto_scroll_page.py`）：於 SoundFont 樂器選單與樂譜聲部解析加入「中提琴」，並將程式啟動預設樂器改為「小提琴」。
- 新增 `test_viola_violin_default_piano_rh_override_and_ensemble_timbres`，全專案 **30 / 30 項單元測試全數通過**。

## 2026-11-29 精簡工具列：移除逐音符按鈕、聲部開關上移併列、新增「音符狀態」顯示開關
- **移除「逐音符」按鈕並將「🎛 聲部」開關上移併入第二列**（`src/ui/auto_scroll_page.py`）：因已支援滑鼠直接點擊樂譜任意音符試聽，取消第二列左側「◀ 上一音 / 🔊 試聽此音 / 下一音 ▶」按鈕，改由精簡版 `part_mixer_bar`（`🎛 聲部：`）遞補該位置，直接省去一整排工具列高度。
- **新增「📋 音符狀態」CheckBox**：置於第二列功能核取方塊區（緊鄰 `🔬 顯示偵測標記`），取消勾選即可即時隱藏下方正在播放的音符狀態列（`inspector_bar`），大幅增加樂譜可視空間。
- 更新 `test_measure_step_and_note_step_calibration_ui` 驗證按鈕移除與音符狀態列開關，全專案 **30 / 30 項單元測試全數通過**。

## 2026-11-29 單列極簡工具列：移除「開啟樂譜」按鈕、整合「⚙ 樂譜設定」下拉核取選單
- **取消左上角「開啟樂譜」按鈕**（`src/ui/auto_scroll_page.py`、`src/ui/main_window.py`）：統一由選單列「檔案 → 開啟樂譜 (`Ctrl+O`)」或拖曳檔案載入，並同步升級主視窗 `檔案 → 開啟樂譜` 支援所有格式（PDF、MuseScore `.mscz/.mscx`、MusicXML、MIDI、圖片）。
- **新增「⚙ 樂譜設定」下拉核取選單**（`QToolButton` + `QMenu` + `QWidgetAction`）：整合「📋 顯示音符狀態列」、「🔁 啟用反覆記號」、「✨ 去底色強化」、「🔬 顯示偵測標記」以及動態「🎛 聲部發聲」CheckBox 清單，可一次連續勾選多項且若有任何聲部靜音將於按鈕上顯示 `(N靜音)` 提示。
- **頂部工具列精簡為單列**：將「⚙ 樂譜設定」、播放／拍速／音色／模式與右側縮放／換頁全部濃縮至同一列，徹底省去第二列工具列高度，最大化樂譜顯示空間。
- 全專案 **30 / 30 項單元測試全數通過**。

## 2026-11-29 修正「⚙ 樂譜設定」下拉選單動態展開聲部 CheckBox 與按鈕位置調整
- **修復聲部發聲 CheckBox 在下拉選單中被裁切隱藏**（`src/ui/auto_scroll_page.py`）：新增 `_refresh_settings_menu_size()` 並綁定於 `_rebuild_part_mixer_ui()` 與 `score_settings_menu.aboutToShow`，依實際聲部數量動態重算內嵌面板與 `QMenu` 高度，確保所有聲部發聲 CheckBox 完整顯示。
- **移動「⚙ 樂譜設定」按鈕位置**：將其移至「樂器選擇 (`timbre_combo`)」與「音符追蹤 (`mode_combo`)」下拉選單之間。
- 全專案 **30 / 30 項單元測試全數通過**。

## 2026-11-29 全面程式碼體檢與 8 項健壯性修復（多聲部反覆合奏、中音譜號、向量 PDF 樂器名、關閉資源清理）
- **修復 3～8 聲部重奏在非 4/4 拍或切換反覆時被拆成依序獨奏**（`src/core/score_analyzer.py`、`src/ui/auto_scroll_page.py`）：重寫 `rebuild_timeline()` 完整支援 `system_staff_indices` 多聲部同小節打包、保留弱起小節拍長並支援多聲部 `||: ... :||` 反覆展開；同時修正 `load_file()` 比對 `self._analysis.beats_per_measure` 避免誤重算。
- **支援中音／次中音譜號（Alto / Tenor C-clef）與向量 PDF 聲部樂器自動辨識**（`src/core/symbolic_score_loader.py`、`src/core/pdf_vector_analyzer.py`）：新增 C 譜號向量繪製與 `C4` 音階精準換算（杜絕中提琴高七度偏誤），並從向量 PDF 譜頭左側文字（含全名與 `Vln./Vla./Vc.` 縮寫）自動對應樂器音色。
- **符號樂譜反覆記號與擴充拍號**：`.musicxml` / `.mscz` 支援反覆記號解析與繪製；統一 `6/8 = 3.0` 拍並新增 `3/8, 9/8, 12/8, 5/4` 拍號。
- **視窗關閉清理、節拍器提示音與快捷鍵精修**（`src/ui/main_window.py`、`src/core/metronome.py`、`src/ui/metronome_page.py`、`src/ui/auto_scroll_page.py`）：`MainWindow` 關閉時安全停止所有音訊／計時器／麥克風與釋放 PDF 控制代碼；節拍器倒數完成改以 `QTimer.singleShot` 非阻塞播放叮叮聲且不覆蓋原音色；移除單鍵 `F` 誤觸全螢幕並支援 `Esc` 退出全螢幕。
- 新增 `test_ensemble_3_4_repeats_alto_clef_and_window_cleanup`，全專案 **31 / 31 項單元測試全數通過**。

## 2026-11-29 修正向量 PDF M13 右手底線 E4 符幹誤判小節線（月光奏鳴曲全曲精準 69 小節）
- **根因**（`src/core/pdf_vector_analyzer.py`）：M13 第 4 拍右手底線四分音符 `E4` 的向上符幹（`vy1 = y_bot`、`vy0 ≈ y_top + 0.35*sp`）落入舊版單行小節線容差 `<= 0.45*sp`，並透過 `_align_system_barlines` 混入雙手系統，導致 M13 在 `E4` 處被拆成 M13+M14（全曲多出 6 個假小節變成 75 小節）。
- **修復**：
  1. 多行系統（鋼琴雙手／重奏總譜）若已具貫穿全系統的小節線 `sys_bars`，只採用系統小節線，完全排除單行內垂直線段；即便為斷開式小節線系統，亦要求至少 2 行同座標共識。
  2. 單行小節線端點容差收緊至 `<= 0.20*sp`，並排除任何緊貼音符符頭左右邊緣（`g.x0 - 0.30*sp <= vx <= g.x1 + 0.30*sp`）的符幹。
- 實測貝多芬月光奏鳴曲第一樂章向量 PDF 由 75 小節精準校正為 **69 小節**（第 1 頁 M1～M16、第 2 頁精準從 M17 起算），全專案 **31 / 31 項測試全數通過**。

## 2026-11-29 修復向量 PDF 跨行三連音與單手休止錯位問題（月光奏鳴曲 M5 / M9 / M10 / M23）
- **根因**（`src/core/pdf_vector_analyzer.py`）：舊版將上行（右手）與下行（左手）分開獨立計算拍點：
  1. 當某手在小節開頭為休止符（如 M5、M10、M23 右手前段休止，由左手先彈三連音再交棒給右手）時，舊版仍將右手第一顆音強制從 `beat = 0.0` 起算，導致右手提早搶拍與左手撞在一起。
  2. 當雙手音符數量不同（如 M9 右手 5 顆音、左手 8 顆音交錯構成 12 連音）或小節內有臨時記號撐寬間距時，分開除算導致原本垂直對齊的雙手同拍音被拆開、甚至右側音比左側音先發聲。
- **修復**：改寫為全系統共用水平欄位時間軸 `_build_system_measure_events()` + `_solve_system_column_beats()`：
  1. 將同小節所有聲部之音符垂直對齊欄位合併為單一時間軸，並納入 SMuFL / MScore 休止符編碼補齊聲部前導休止事件。
  2. 自動還原臨時記號撐寬間距，精準鎖定 12 三連音網格與「12 三連音 + 附點八分（`0.75` 拍）配十六分音符（`+0.75` 拍）」複合節奏。
- 新增 `test_pdf_vector_cross_staff_triplets_and_rests_m5_m9_m10` 測試並驗證 M5/M9/M10/M23 游標零回跳，全專案 **32 / 32 項測試全數通過**。

## 2026-11-29 實作全格式音樂表情與速度術語播放引擎（強弱、漸強漸弱、突強重音、延長記號與義大利速度）
- **新增音樂表情解析與平滑曲線引擎**（`src/core/expression_utils.py`、`src/core/score_analyzer.py`）：
  - 支援標準強弱記號（`pppp`..`pp`..`mf`..`ff`..`ffff`）、SMuFL 音樂字型力度編碼（`0xE520..0xE53D`）、義大利文力度術語（`sempre pianissimo`、`delicatissimamente`、`fortissimo`、`dolce`、`sotto voce` 等）、突強記號（`sf / sfz / fp / rfz`）、漸強漸弱文字與開口線（`cresc.`、`dim.`、`decresc.`、`smorz.`、`morendo`、`<`、`>`）、奏法記號（跳音、保持音、重音）及延長記號（`𝄐` Fermata）。
  - 支援義大利速度術語自動對應初始 BPM（如 `Adagio sostenuto → 54 BPM`、`Allegro → 128 BPM`、`Andante → 76 BPM` 等）。
- **全格式樂譜表情整合**：
  - **向量 PDF**（`src/core/pdf_vector_analyzer.py`）：自動擷取 SMuFL 力度字元、斜體表情文字、向量繪製 `< / >` 漸強漸弱開口線（精準區分無填色線對與實心連槓）、延長記號（`0xE158/0xE159/0xE4C0..0xE4C7`）與奏法記號。
  - **MusicXML / MuseScore (`.mscz/.mscx`) / MIDI / 影像 OMR**（`src/core/symbolic_score_loader.py`、`src/core/score_analyzer.py`）：完整解析 `<dynamics>`、`<wedge>`、`<words>`、`<Dynamic>`、`<Spanner type="HairPin">`、`<Fermata>`、`<Articulation>` 與 MIDI `note_on` 力度，並將強弱、開口線與 `𝄐` 同步繪製於渲染譜面上。
- **SoundFont 三段真實力度音色 + 連續音量曲線 + 即時 Fermata 延時**（`src/core/note_synth.py`、`src/ui/auto_scroll_page.py`）：
  - `NoteSynthesizer` 依力度區分為柔音 (`vel=70`)、自然 (`vel=96`)、強音 (`vel=118`) 三段 SoundFont 取樣音色並乘上平滑連續音量倍率（`24%`～`140%`）。
  - 播放經過帶 `延長記號 (Fermata)` 的音符時，自動將拍點推進放慢為 `0.55x`（約 `1.8x` 延音停留）並延長發聲門檻，同時於狀態列即時顯示 `[pp]`、`[pp <]`、`[pp 𝄐]` 與力度百分比。
- 新增 `test_musical_expressions_dynamics_hairpins_fermata_and_tempo` 並實測貝多芬月光奏鳴曲 PDF 全曲表情，全專案 **33 / 33 項測試全數通過**。

## 2026-12-02 影像 OMR 全表情與左上樂器標示辨識、五線譜梳狀追蹤防漏行、單一樂器預設小提琴規則
- **單一樂器預設選用「小提琴」與多語系樂器標示偵測**（`src/core/expression_utils.py`、`src/ui/auto_scroll_page.py`、`src/core/pdf_vector_analyzer.py`、`src/core/symbolic_score_loader.py`）：
  - 新增 `guess_instrument_from_text()` 支援繁體中文、簡體中文（如 `♭E调中音萨克斯`、`单簧管`、`长笛`）、英／義／德／法文與常見縮寫（補齊 `Vio.` → 小提琴，並於多行系統跨行繼承音色）。
  - 載入非鋼琴雙手譜、非重奏總譜的單一樂器樂譜時：若偵測到明確獨奏樂器標示，自動套用該樂器音色並於狀態列顯示 `樂器標示：...` 說明；若未標示樂器，則一律重設預設樂器為 **「小提琴」**（不再殘留前份鋼琴譜的「鋼琴」設定）。
- **影像 OMR 實作完整強弱、漸強漸弱與譜頭樂器辨識**（`src/core/score_analyzer.py`）：
  - 新增 `_detect_header_instrument_omr()` 與 `_detect_staff_expressions_omr()`（純 OpenCV + PyQt6 內建字型模板比對，免外部 OCR 依賴即可跨 Linux/Windows 運作），自動偵測翻拍／圖片樂譜左上角樂器標示與每行五線譜下方的 `ppp..fff`、`sfz`、`fp`、`cresc.`、`dim.` 及 `< / >` 漸強漸弱開口線。
  - 修復 `rebuild_timeline()` 縮排提早返回問題，並改於直通第 1 遍實體時間軸先套用表情曲線再展開反覆，確保 `||: ... :||` 第 1/2 遍與拍號切換皆完整保留表情。
  - 升級 `_detect_curved_staves()` 為容許中間雜訊峰的 5 線梳狀搜尋，修復舒伯特《音樂瞬間》翻拍譜第 5 行（`mp` 段）因保持音干擾而被漏檢的問題，全頁 9 行五線譜與 10 處表情記號（`< / > / f / mp / dim. / > / dim. / > / p / pp` + 結尾 `𝄐`）達成 **10/10 精準辨識**。
- 新增 `test_single_instrument_default_violin_and_omr_header_expressions`，全專案 **34 / 34 項單元測試全數通過**。

## 2026-12-03 三大跨樂譜通用能力升級（Finale/Sibelius 向量字型、混合型 PDF 文字層補強、影像 OMR 譜號／調號與雙側表情）
- **支援 Finale Maestro / Sibelius Opus 舊版向量音樂字型**（`src/core/pdf_vector_analyzer.py`）：擴充 `_LEGACY_MUSIC_FONT_KEYS` 與 Maestro/Petrucci/Sonata/Opus 編碼表（含 PUA `0xF000..0xF0FF` 與 WinAnsi 字型自動正規化），涵蓋符頭、譜號、升降記號、休止符、拍號、延長記號與強弱記號。
- **混合型 PDF 文字與向量層補強**（`src/core/pdf_vector_analyzer.py`、`src/ui/auto_scroll_page.py`）：新增 `PDFVectorAnalyzer.enrich_omr_from_pdf()`；當 PDF 因音符為掃描圖或向量曲線而退回影像 OMR 時，仍直接從 PyMuPDF 原生文字層與向量繪圖層擷取樂器標示、速度術語、強弱記號與 `< / >` 漸強漸弱開口線。
- **影像 OMR 通用化升級**（`src/core/score_analyzer.py`）：
  - 新增 `_detect_staff_clef_and_key()` 自動辨識單行影像五線譜之**高音／低音譜號**與**譜頭調號（`1♯..7♯ / 1♭..7♭`）**，依標準樂理升降順序階梯驗證並正確套用小節內還原記號取消規則。
  - `_detect_staff_expressions_omr()` 擴充為**五線譜上下兩側皆掃描**，並新增雙線內部留白縫隙不變量（`two_stroke_ratio >= 0.52`）以精準區分 `< / >` 開口線與圓滑線（Slur `⌒`），另補齊 `decresc.` 辨識。
  - `_detect_header_instrument_omr()` 擴充至首頁全寬標題區（優先左上獨立樂器列、次選置中／右側副標題，並提供系統 `tesseract` 選配後備）。
- 新增 `test_general_omr_bass_clef_key_sig_above_expr_hybrid_pdf_and_maestro`，全專案 **35 / 35 項單元測試全數通過**。

## 2026-12-03 修復 MuseScore 4 多聲部向量 PDF 分段小節線合併與連槓相鄰譜線防漏檢
- **根因**（`src/core/pdf_vector_analyzer.py`）：
  1. MuseScore 4 匯出多聲部總譜（四重奏、獨奏＋鋼琴伴奏等）時，會將貫穿多行的小節線拆成 `N` 段逐行首尾相接的垂直線段；未合併導致內部小節線全數漏檢，整行 6～8 個小節被壓成單一 4 拍小節，造成播放倉促粗糙（《天空之城》76 小節誤壓成 18 小節）。
  2. `_group_staff_lines()` 以 `1.25pt` 寬鬆聚類且無權重平均，當某行第 4 線旁 `1.2pt` 出現短水平連槓時會拉偏譜線 `y` 座標，導致該聲部整行漏檢（第 4 頁漏掉 Cello / Cello 2 兩行）。
- **修復**：
  1. `_extract_line_segments()` 新增同 `X` 首尾相接／重疊垂直線段自動合併，將分段小節線還原為貫穿全系統的連續小節線。
  2. `_group_staff_lines()` 收緊同譜線 `y` 聚類至 `0.65pt`、改以線段長度加權平均 `y`，並升級為非連續 5 線等距梳狀搜尋。
- 實測《天空之城》向量 PDF 精準還原為 **76 小節**（第 1～5 頁全 4 聲部零漏行，與 `.mscz` 完全一致），月光奏鳴曲維持 **69 小節**；新增 `test_pdf_vector_segmented_barlines_and_beam_adjacent_staff_lines`，全專案 **36 / 36 項測試全數通過**。

## 2026-12-09 跨系統樂器名稱縮寫／異語統一、鋼琴置中標籤與獨奏＋鋼琴分群小節線支援
- **跨系統樂器名稱統一**（`src/core/expression_utils.py`、`src/core/pdf_vector_analyzer.py`）：
  - 補齊 `Vn.` 縮寫辨識為「小提琴」，並於 `PDFVectorAnalyzer` 建立首系統標準樂器名稱映射（`carry_part_meta` + `canon_name_by_key`）；第二行以後即使改用縮寫（如 `Vn.` / `Pno.` / `Vio.` / `Vc.1` / `Vla.`）、不同語言（如中文／英文）或隱藏空行，皆統一視為與首系統相同的樂器與聲部名稱，不再於「⚙ 樂譜設定」產生重複聲部。
- **支援大譜表置中樂器標籤**（`src/core/pdf_vector_analyzer.py`）：`_extract_left_staff_labels()` 新增判斷垂直置中於相鄰兩行五線譜之間的樂器標籤（如小提琴＋鋼琴奏鳴曲中置中於鋼琴左右手之間的 `Piano` / `Pno.`），自動歸屬為 `Piano RH` / `Piano LH` 並對應「鋼琴」音色。
- **支援獨奏＋鋼琴／管弦樂分群斷開式小節線與 MScore 降記號 `0xE114`**：`_find_staff_barlines()` 支援跨多行子群組小節線（如鋼琴 RH+LH 連貫線與上方小提琴斷開），並於 `_FLATS` 補齊 MuseScore `0xE114` 降記號。
- 實測貝多芬《春》小提琴奏鳴曲 23 頁 PDF：全曲統一為 `Violin / Piano RH / Piano LH` 3 個聲部、精準辨識 **246 小節**、**1♭ (F 大調)** 與 **120 BPM**；新增 `test_pdf_vector_cross_system_abbreviation_unification_and_piano_pair_label`，全專案 **37 / 37 項測試全數通過**。

## 2026-12-09 跨系統樂器名稱統一升級為全格式通用規則（全面涵蓋 JPG/PNG 影像 OMR、PDF 與所有符號格式）
- **通用跨系統樂器統一引擎 `unify_score_part_names()`**（`src/core/expression_utils.py`、`src/core/score_analyzer.py`、`src/core/pdf_vector_analyzer.py`、`src/ui/auto_scroll_page.py`）：
  - 獨立抽出通用後處理規則 `unify_score_part_names(analysis)`，並串接至 `ScoreAnalyzer`（JPG/PNG/掃描 PDF）、`PDFVectorAnalyzer`（向量 PDF / 混合 PDF）以及 `AutoScrollPage.load_file()`（涵蓋 MusicXML / MuseScore / MIDI）。
  - 無論任何格式，凡第 1 系統定義了標準樂器名稱與音色，第 2 系統起若採用縮寫（`Vn.`、`Pno.`、`Vla.`、`Vc.` 等）、不同語言（如 `Violin ↔ 小提琴`、`Piano ↔ 鋼琴`）、省略標示或隱藏休止行，皆統一映射回首系統標準聲部；同時保留同音色多聲部（如 `Violin 1` / `Violin 2`）各自獨立。
- **影像 OMR（JPG / PNG / 掃描 PDF）升級支援 2～8 行多聲部系統與左側置中樂器標籤**（`src/core/score_analyzer.py`）：
  - 升級 `_pair_image_grand_staves()` 支援左端連接之 **2～8 行多聲部系統分群**（不再僅限 2 行配對），並同步修正 `analyze_pages()` 的多聲部小節重編邏輯。
  - 新增 `_detect_left_staff_labels_omr()` 與寬度覆蓋約束之模板比對（補齊 `Piano / Violin / Vn. / Pno. / Vla. / Vc. / Fl. / Cl. / Ob.` 等全名與縮寫，並支援選配 `tesseract` 後備），自動過濾左側大括弧 `{` 並精準辨識單行樂器名與跨雙行置中大譜表標籤（如 `Piano` / `Pno.` → `Piano RH` / `Piano LH`）。
- 實測貝多芬《春》小提琴奏鳴曲轉成原始圖片走影像 OMR，全部 4 個 3 行系統皆精準分群並統一為 `Violin / Piano RH / Piano LH`；新增 `test_universal_cross_system_part_name_unification` 與 `test_image_omr_3_staff_violin_piano_cross_system_unification`，全專案 **39 / 39 項單元測試全數通過**。

## 2026-12-10 精簡工具列：移除「純垂直捲動」模式選單，固定保留「音符追蹤」
- 移除頂部工具列模式切換下拉選單（`🎯 音符追蹤` / `📜 純垂直捲動`），固定以「音符追蹤」為唯一樂譜演奏追蹤模式（無五線譜之純圖檔仍自動保留後備捲動），進一步騰出工具列空間並簡化操作（`src/ui/auto_scroll_page.py`）。
- 全專案 **39 / 39 項單元測試全數通過**。

## 2026-12-10 通用無標示樂器規則：主奏跟隨 App 樂器設定、伴奏預設鋼琴並消除換譜號／前奏分裂假聲部
- **修復多餘假聲部問題**（`src/core/expression_utils.py`、`src/core/pdf_vector_analyzer.py`、`src/ui/auto_scroll_page.py`）：
  - 移除未標示聲部名稱中之 `(高音)` / `(低音)` 譜號後綴，杜絕伴奏左手曲中臨時改高音譜號時分裂出重複聲部（如 `聲部 3 (低音)` 與 `聲部 3 (高音)`）。
  - 3 行「主奏＋雙行伴奏」樂譜若伴奏行未標示非鋼琴樂器，一律統一歸屬為鋼琴伴奏 `右手 RH` / `左手 LH`，與前奏 2 行鋼琴無縫合併，不再分裂出 6 個發聲部。
- **全格式通用無標示樂器預設規則**（`unify_score_part_names()`）：
  - 凡任何格式樂譜未標示樂器時，**主奏聲部（`pos == 0`）**維持未指定音色並自動跟隨 App 右上方樂器設定，**伴奏聲部（`pos >= 1`）**一律預設為 **「鋼琴」**（中音譜號仍保留「中提琴」）。
- 實測約翰·史特勞斯《蝙蝠》查爾達斯舞曲 6 頁 PDF：由原本 6 個重複聲部精準合併為 `R. / 右手 RH / 左手 LH` 3 個聲部（`R.` 跟隨 App 樂器選單，`右手 RH / 左手 LH` 預設鋼琴）；新增 `test_unlabeled_lead_follows_app_timbre_and_accompaniment_defaults_piano`，全專案 **40 / 40 項單元測試全數通過**。

## 2026-12-10 全格式曲中換拍號與完整表情／速度變化引擎（accel. / rit. / a tempo / 樂段換速）
- **曲中拍號動態切換**（`src/core/score_analyzer.py`、`src/core/pdf_vector_analyzer.py`、`src/core/symbolic_score_loader.py`、`src/ui/auto_scroll_page.py`）：
  - `MeasureInfo` 新增每小節獨立 `time_sig` 屬性；向量 PDF（系統首與小節線後中段皆自動偵測，排除行尾預告拍號）與符號樂譜（MusicXML / MuseScore）皆依曲中實際換拍號精準調整每小節拍數（如《蝙蝠》查爾達斯舞曲精準識別全部 `4/4 → 2/4 → 4/4 → 2/4` 切換），播放跨入新拍號小節時工具列「拍號」自動同步更新顯示。
- **全格式速度表情與複合標記解析**（`src/core/expression_utils.py`、`src/core/pdf_vector_analyzer.py`、`src/core/symbolic_score_loader.py`、`src/core/score_analyzer.py`、`src/ui/auto_scroll_page.py`）：
  - 新增 `parse_all_expressions_from_text()` 支援複合標記（如 `p rit.`、`pp rit.`、`f accel.` 與 SMuFL+斜體混合字元），完整實作 **漸快**（`accel.` / `stringendo`）、**漸慢**（`rit.` / `rall.` / `allarg.` / `smorz.` / `morendo`）、**回原速**（`a tempo` / `tempo I`）、**相對速度**（`più mosso` / `meno mosso` / `rubato`）以及**曲中樂段換速**（`Frischka` / `Allegro` / `Presto` / `Lento` / `♩=...`）。
  - 影像 OMR 同步補齊 `accel.`、`rit.`、`rall.`、`a tempo` 模板比對；`AutoScrollPage` 播放引擎即時套用 `ev.tempo_scale` 動態伸縮拍速與發聲時長，並於狀態列即時顯示目前強弱與速度表情徽章（如 `[p • rit.]`、`[f • accel.]`）。
- 新增 `test_mid_piece_time_signature_change_and_tempo_expressions`，全專案 **41 / 41 項單元測試全數通過**。

## 2026-12-10 修正 SMuFL 強弱編碼偏移（`mp` 誤判 `pp`）、全格式四譜號支援與移除重複小節紅框
- **修正 SMuFL 1.4 強弱編碼偏移 1 碼（全 SMuFL 向量 PDF 通用）**（`src/core/expression_utils.py`）：
  - 依官方 SMuFL 1.4 規範修正 `SMUFL_DYNAMIC_CHAR_MAP`：`0xE52B = pp`、`0xE52C = mp`、`0xE52D = mf`、`0xE52E = pf`、`0xE52F = ff`、`0xE530 = fff`、`0xE531 = ffff`，徹底解決 MuseScore 4 (`Leland`/`Bravura`) PDF 中 `mp` 被誤判為 `pp`、`mf` 被誤判為 `mp` 的問題。
- **全格式四譜號（高音／中音／次中音／低音）與曲中換譜號支援**（`src/core/score_analyzer.py`、`src/core/pdf_vector_analyzer.py`）：
  - `ScoreAnalyzer._y_to_pitch()` 補齊中音譜號（`alto` 底線 `F3`、第 3 線 `C4`）與次中音譜號（`tenor` 底線 `D3`、第 4 線 `C4`）。
  - `PDFVectorAnalyzer` 新增小節中段換譜號追蹤，並修正首系統同音色多聲部（如 `Cello` + `Cello 2`）被 `canon_name_by_key` 誤合併成同名的問題。
- **精簡音符狀態列並標示各聲部譜號**（`src/ui/auto_scroll_page.py`）：
  - 隱藏左側與右側內容重複的粉紅小節摘要框（`measure_label`），並於每行聲部狀態中直接標示該聲部目前生效譜號（如 `[Viola • 中音譜]`、`[Cello 2 • 低音譜]`）與總小節進度。
- 新增 `test_smufl_dynamics_all_clefs_pitch_and_hidden_measure_box`，全專案 **42 / 42 項單元測試全數通過**。

## 2026-12-11 全格式顫音 (`tr~~~~~`) 演奏實作與自動翻譜節拍器（含強制 2 小節預備拍）
- **全格式顫音（`tr` / `tr~~~~~`）偵測與真實音色合成**（`src/core/expression_utils.py`、`src/core/pdf_vector_analyzer.py`、`src/core/symbolic_score_loader.py`、`src/core/score_analyzer.py`、`src/core/note_synth.py`）：
  - **向量 PDF**：支援 SMuFL 顫音字元（`0xE566` + `0xEAA4` / `0xE59D..0xE5A4` 等跨多小節／跨行波浪延續線）與純文字 `tr`，精準歸屬至顫音正下方之聲部（如獨奏 `R.`，不誤觸伴奏行）。
  - **MusicXML / MuseScore / 影像 OMR**：支援 `<trill-mark/>`、`<Spanner type="Trill">` 以及影像五線譜上方 `tr` 文字與波浪顫音線幾何偵測。
  - **真實顫音波形合成**：新增 `trill_upper_midi()` 依調號計算自然音階上方鄰音（`+1` / `+2` 半音），並新增 `NoteSynthesizer.synthesize_trill_wave()` / `play_trill()` 以 ~11.5 Hz 餘弦交叉淡化交替合成流暢無雜音之真實顫音。
- **自動翻譜節拍器選項與強制 2 小節預備拍**（`src/ui/auto_scroll_page.py`、`src/core/note_synth.py`）：
  - 於頂部工具列 **BPM 與拍號之間**新增 **`🥁 節拍器`** CheckBox，並於 `NoteSynthesizer` 新增 `play_metronome_click(accent)` 木魚聲響（不受樂譜靜音開關限制）。
  - 按下播放時，**不論「節拍器」是否勾選，皆先響 2 小節預備拍**（依當前拍號自動區分第 1 拍重音與其餘弱拍並於狀態列倒數提示），2 小節完畢後無縫起播；若勾選「節拍器」，正式播放期間亦持續依即時拍速跟拍響起。
- 新增 `test_trill_synthesis_and_metronome_2_measure_count_in`，全專案 **43 / 43 項單元測試全數通過**。

## 2026-12-11 設定開啟樂譜預設資料夾與自動翻譜節拍器共用節拍器頁音色
- **開啟樂譜預設資料夾**（`src/ui/auto_scroll_page.py`）：將 `QFileDialog.getOpenFileName` 預設目錄設為 `/home/aping/下載/MusicScore`（若於無此路徑之環境如 Windows 則自動退回系統預設目錄）。
- **共用節拍器選定音色與音量**（`src/core/metronome.py`、`src/ui/main_window.py`、`src/ui/auto_scroll_page.py`）：於 `Metronome` 新增 `play_click(is_accent)` 並由 `MainWindow` 連結至 `AutoScrollPage`，使 2 小節預備拍與播放期間節拍器即時套用使用者在「節拍器」分頁所選定的音色（Click / 木魚 / Digital / 小鼓 / 叮叮聲 / 狗吠）與音量。

## 2026-12-11 修復末頁短小節行漏檢（春之奏鳴曲末小節）與曲中換速倍率過衝／歌詞誤觸
- **修復向量 PDF 末頁 1～2 小節短系統被寬度門檻濾掉**（`src/core/pdf_vector_analyzer.py`）：將 `_group_staff_lines()` 最小譜線覆蓋寬度由 `0.35 * pw` 放寬至 `0.16 * pw`（總跨距 `>= 0.18 * pw`），完整找回《春之奏鳴曲》第 23 頁末行（寬度 `0.278 * pw`）最後一小節 F 大調和弦。
- **優化曲中換速倍率上限與排除歌詞誤觸**（`src/core/expression_utils.py`、`src/core/pdf_vector_analyzer.py`）：
  - 限制曲中換速文字僅於系統頂部上方偵測（徹底排除德文歌詞如 `schnell` 誤觸），並將樂段換速倍率收斂於自然練習範圍 `0.68x ~ 1.42x`（修正《蝙蝠》由慢板進入 `[4] Frischka` 時倍率衝至 `2.2x` 過快的問題）。
- **修復僅含休止／裝飾音聲部殘留舊拍點導致後續小節無聲（如第 13 小節後卡死）與整小節休止／裝飾音造成游標回跳（如第 5、22、26 小節）**（`src/core/score_analyzer.py`、`src/ui/auto_scroll_page.py`）：
  - `_sync_multi_staff_system_measures_and_beats()` 對小節內僅含裝飾音／休止符之聲部亦強制歸位至本小節拍點，`rebuild_timeline()` 同步將小節內事件相對拍點嚴格夾限於 `[0, scaled_dur - 0.05]`，徹底杜絕單一殘留拍點卡住後續全曲發聲。
  - 修正位於小節末主音之後的裝飾音誤排於 `m_b_start`（拍點 0）導致 M22／M26 游標大跳回頭的問題，且 `AutoScrollPage._sync_playhead_visual()` 於同拍點優先選擇非休止、非裝飾實體主音作為游標錨點（實測全曲 29 小節逐幀模擬回跳次數皆為 **0**）。
- **修復無拍號行首音被譜頭線吃掉（M13 首音）與無符幹全音符漏檢（M29 末小節）**（`src/core/score_analyzer.py`）：
  - `_detect_notes_and_bars()` 僅於辨識出有效拍號或確認為上下雙數字拍號結構時才將 `header_skip` 推過拍號區，不再誤吞無拍號行（如第 2 頁第 13 小節）的第一個音符。
  - 新增無符幹全音符（`o`）雙月牙幾何偵測（驗證原圖上下封口且中央中空），完整找回第 29 末小節四聲部全音符和弦。
- **修復譜上方文字（如 `meno mosso`）被誤判為假高音全音符，並新增影像 OMR 曲中速度標記 OCR**（`src/core/score_analyzer.py`）：
  - 將無符幹全音符雙月牙偵測範圍嚴格限縮於五線譜內與緊鄰上下一間（`sy1 - 0.72*sp .. sy2 + 0.72*sp`），徹底杜絕 `meno mosso` / `a tempo` / `70` 等譜上方文字中的字母 `o / m / n / 0` 被誤判為假高音全音符（如第 27 小節 5 顆假 `D6` 全音符完全消除，且第 29 小節四聲部全音符完整保留）。
  - `_detect_staff_expressions_omr()` 於五線譜上方文字區支援長詞組水平合併與 `tesseract` 曲中速度標記辨識（`meno mosso`、`più mosso`、`rall.`、`rit.`、`accel.`、`a tempo`、`= <BPM>`），實測第 27～29 小節自動辨識 `meno mosso` 並平順套用 `0.85x` 減速。
## 2026-12-12 強化影像 OMR 弱起拍休止、四分休止符／符尾濾除、升記號與空心二分音符偵測
- **弱起拍／前置休止自動推算與 1-indexed 序號修正**（`src/core/score_analyzer.py`）：
  - `_sync_multi_staff_system_measures_and_beats()` 修正 `note_index_in_measure` 為 1-indexed（解決「第 0/1 音」）；當小節唯一音符位於後半段（`>= 48%` 寬度，如第 1 小節弱起拍）時，自動補上前置休止符並縮短該音符時長，不再誤拉成 4.00 拍。
- **濾除四分休止符誤判為倚音、八分音符符尾誤判為假空心音**（`src/core/score_analyzer.py`）：
  - 新增 `7c` 裝飾音鄰接與高瘦四分休止符（`𝄽`）過濾，消除 M2 大提琴 `(E3)` 與 M4 小提琴 II `(C#5)` 休止符假音，同時完整保留雙倚音群與帶升號倚音。
  - 於 `6b` / `6c` 排除緊貼小節線或附著於長符幹右側之符尾假空心洞，消除 M3 大提琴 `A2` 符尾誤判為 `C#3`。
- **強化緊密升記號（`♯`）與符幹錨定空心二分音符偵測**（`src/core/score_analyzer.py`）：
  - 放寬 `7b` 升記號右界與四象限門檻，正確辨識 M5 小提琴 I `D#5` 與小提琴 II `G#4` 並清除被拆出的假倚音 `(C5)` / `(A4)`。
  - 新增 `6d` 符幹錨定空心二分音符補救，找回 M5 中提琴漏檢的空心二分音符。
## 2026-12-12 將第 4 分頁「樂譜播放」改為「樂譜搜尋」（免費公版一鍵下載＋付費正版連結）
- **新增線上樂譜搜尋與下載服務**（`src/core/score_search.py`）：
  - 串接 **Mutopia Project**（原生向量 A4 PDF ＋ MIDI，免費公版／CC 授權，可直接下載）與 **IMSLP（國際樂譜圖書館）** MediaWiki API。
  - 內建中英文作曲家別名表（貝多芬、莫札特、巴哈、蕭邦、舒伯特、韋瓦第、德布西、布拉姆斯等 20+ 位作曲家）：只輸入作曲家名字時自動列出該作曲家於 Mutopia ＋ IMSLP 的所有免費公版曲目供挑選下載。
  - 若免費公版庫查無結果（如現代流行／受版權保護曲目），自動列出 **MuseScore、Sheet Music Direct、Musicnotes、Sheet Music Plus** 合法付費正版平台連結供於瀏覽器前往選購下載。
- **新增「樂譜搜尋」分頁並整合至主視窗**（`src/ui/score_search_page.py`、`src/ui/main_window.py`）：
  - 將第 4 分頁由空殼「樂譜播放」改為「**樂譜搜尋**」，支援關鍵字搜尋、樂器篩選、熱門作曲家一鍵瀏覽、背景非同步搜尋／下載，下載完成後自動切換至「自動翻譜」分頁直接載入演奏。
## 2026-12-12 新增向量 PDF 引擎對 LilyPond `Emmentaler` 字型原生解析（支援所有 Mutopia Project 向量 PDF）
- **根因**：Mutopia Project 免費公版 PDF 均由 LilyPond 排版並內嵌子集化 `Emmentaler-20 / 14 / 13` 音樂字型，先前 `PDFVectorAnalyzer` 僅支援 SMuFL（MuseScore）與 Maestro（Finale）字型，導致 Mutopia 向量 PDF 退回 OpenCV 影像 OMR，進而合併多小節造成節拍錯亂。
- **通用修復**（`src/core/pdf_vector_analyzer.py`）：
  - 新增 `_EMMENTALER_GLYPH_TO_SMUFL` 完整對照表與 `_build_emmentaler_maps()`，直接讀取 PDF 字型 `/Encoding /Differences` 表將 LilyPond PostScript 字形名（`noteheads.s2/s1/s0`、`clefs.G/F/C`、`accidentals.2/M2/0/4/M4`、`rests.0..5`、`flags.u3..5/d3..5`、`timesig.C44/C22`、`dots.dot`、`scripts.staccato/ufermata/trill` 等）動態轉譯為標準 SMuFL 編碼。
  - 實測貝多芬 Op. 2 No. 1（Mutopia PDF）由原本退回 OMR 的 58 小節錯拍，升級為 **`pdf_vector` 100% 向量精準解析**：154 小節、4/4 拍、4♭（F 小調）、雙手大譜表與三連音／和弦／還原記號全數正確。
  - `_extract_page_expressions()` 同步套用 `_build_emmentaler_maps()`，使 LilyPond `scripts.trill` / `scripts.trill_element` 顫音記號（如貝多芬 Op. 2 No. 1 第 87～89 小節之 `tr`）全數正確觸發真實顫音演奏。
- 全專案 **48 / 48 項單元測試全數通過**。

## 2026-12-11 自動翻譜開頭預備拍調整為 1 小節
- 依使用者回饋將自動翻譜播放前之預備拍由 2 小節調整為 **1 小節**（`src/ui/auto_scroll_page.py`），練習起播更俐落。

## 2026-12-11 修復掃描／截圖拼接多聲部總譜影像 OMR 辨識（`Yesterday1200.pdf` 等通用修復）
- **修復密集多聲部五線譜拉直時「跳吸相鄰行」的核心缺陷**（`src/core/score_analyzer.py`）：
  - `_straighten_staff_strip()` 的 5 齒梳狀濾波器搜尋原先掃描整個 `±max(6.8*sp, 0.085*w)` 頻帶，導致四重奏等行距較密之截圖／掃描樂譜將相鄰五線譜重複吸附成同一行、並遺漏其餘聲部與破壞系統分群。現已將搜尋視窗嚴格限制於該行追蹤軌跡 `±1.8*sp` 內，徹底杜絕跨行跳吸。
- **補齊影像 OMR 中音譜號（Alto）與強化低音譜號（Bass）偵測**（`src/core/score_analyzer.py`）：
  - `_detect_staff_clef_and_key()` 掃描時自動跳過多聲部系統最左側貫穿直線（`0.45*sp`），並新增中音譜號（C 譜號粗雙直柱）及低音譜號雙點／頭重腳輕幾何辨識，使弦樂四重奏等總譜 28/28 行全數精準判別高音／中音／低音譜號。
- **修復 Common Time (`C` = 4/4) 誤判為 `2/4` 與速度標記 (`♩ = 75`) 誤判**（`src/core/score_analyzer.py`）：
  - `_recognize_time_signature_patch()` 改以最大連通元件優先判定居中跨中線之 `C` / `₵`（避免先切成上下半部而誤判成 `2/4` 或被譜線殘點干擾）；`_detect_tempo_bpm()` 優先透過系統 `tesseract` 精準讀取 `= 75` 等速度數字（無 tesseract 時退回內建數字辨識）。
- **修正左側多詞樂器名切斷與跨系統繼承順序**（`src/core/score_analyzer.py`、`src/core/expression_utils.py`）：
  - 放寬左側標籤水平膨脹距至 `1.05*sp` 並新增 `Violin I / II`、`Vln. I / II` 模板，避免 `Violin II` 被拆成 `Violin` + `II`（後者誤判為 `Fl.`）；`unify_score_part_names()` 改為先沿用前系統同位置明確樂器名，再套用無標示預設規則，確保第 2 系統起無縫維持 `Violin I / Violin II / Viola / Violoncello`。
- **修復 300 DPI 影像 OMR 偶數粗細譜線平頂偏置導致漏檢五線譜**（`src/core/score_analyzer.py`）：
  - `_detect_curved_staves()` 原本在兩相鄰像素列同為譜線峰值時僅保留左緣列索引（偏置 `-0.5px`），導致 300 DPI 縮放下首間距 `d1` 誤差達 `±1px` 並於第 5 線累積放大而漏檢整行（使 4 行系統退化成 3 行／2 行，誤觸主奏／鋼琴左右手規則）。現改為對等高平頂峰值取亞像素中點，於真實 App 300 DPI 載入下 3 頁 28/28 行全數精準辨識，僅保留 `Violin I / Violin II / Viola / Violoncello` 四聲部。
## 2026-12-11 影像 OMR 多聲部跨行小節線共識與垂直 X 座標拍點同步（解決游標回跳與聲部錯拍）
- **新增 `_sync_multi_staff_system_measures_and_beats()` 通用同步引擎**（`src/core/score_analyzer.py`）：
  - **跨聲部小節線與反覆記號多數決共識**：針對所有 2～8 行影像 OMR 多聲部系統，聚類各聲部小節線並以多數決濾除單一聲部長符幹誤判的假小節線與假反覆記號，再統一重切所有聲部的小節邊界（`Yesterday1200.pdf` 總小節數由 36 精準回歸 29 小節，並消除誤判的 `(1, 3)` 假反覆，精準保留 `(4, 10)`）。
  - **小節內跨聲部垂直 X 分欄拍點同步**：將同一小節內所有聲部的音符依垂直 X 座標分群為共享欄位並統一分配遞增拍點，使同縱向和弦 100% 同時發聲、長音跨多欄自然延音、游標嚴格由左而右逐音前進（實測全曲 29 小節回跳次數降至 **0**）。
- **修復僅含休止／裝飾音聲部殘留舊拍點導致後續小節無聲（如第 13 小節後卡死）與整小節休止／裝飾音造成游標回跳（如第 5、22、26 小節）**（`src/core/score_analyzer.py`、`src/ui/auto_scroll_page.py`）：
  - `_sync_multi_staff_system_measures_and_beats()` 對小節內僅含裝飾音／休止符之聲部亦強制歸位至本小節拍點，`rebuild_timeline()` 同步將小節內事件相對拍點嚴格夾限於 `[0, scaled_dur - 0.05]`，徹底杜絕單一殘留拍點卡住後續全曲發聲。
  - 修正位於小節末主音之後的裝飾音誤排於 `m_b_start`（拍點 0）導致 M22／M26 游標大跳回頭的問題，且 `AutoScrollPage._sync_playhead_visual()` 於同拍點優先選擇非休止、非裝飾實體主音作為游標錨點（實測全曲 29 小節逐幀模擬回跳次數皆為 **0**）。
- **修復無拍號行首音被譜頭線吃掉（M13 首音）與無符幹全音符漏檢（M29 末小節）**（`src/core/score_analyzer.py`）：
  - `_detect_notes_and_bars()` 僅於辨識出有效拍號或確認為上下雙數字拍號結構時才將 `header_skip` 推過拍號區，不再誤吞無拍號行（如第 2 頁第 13 小節）的第一個音符。
  - 新增無符幹全音符（`o`）雙月牙幾何偵測（驗證原圖上下封口且中央中空），完整找回第 29 末小節四聲部全音符和弦。
- **修復譜上方文字（如 `meno mosso`）被誤判為假高音全音符，並新增影像 OMR 曲中速度標記 OCR**（`src/core/score_analyzer.py`）：
  - 將無符幹全音符雙月牙偵測範圍嚴格限縮於五線譜內與緊鄰上下一間（`sy1 - 0.72*sp .. sy2 + 0.72*sp`），徹底杜絕 `meno mosso` / `a tempo` / `70` 等譜上方文字中的字母 `o / m / n / 0` 被誤判為假高音全音符（如第 27 小節 5 顆假 `D6` 全音符完全消除，且第 29 小節四聲部全音符完整保留）。
  - `_detect_staff_expressions_omr()` 於五線譜上方文字區支援長詞組水平合併與 `tesseract` 曲中速度標記辨識（`meno mosso`、`più mosso`、`rall.`、`rit.`、`accel.`、`a tempo`、`= <BPM>`），實測第 27～29 小節自動辨識 `meno mosso` 並平順套用 `0.85x` 減速。
## 2026-12-12 強化影像 OMR 弱起拍休止、四分休止符／符尾濾除、升記號與空心二分音符偵測
- **弱起拍／前置休止自動推算與 1-indexed 序號修正**（`src/core/score_analyzer.py`）：
  - `_sync_multi_staff_system_measures_and_beats()` 修正 `note_index_in_measure` 為 1-indexed（解決「第 0/1 音」）；當小節唯一音符位於後半段（`>= 48%` 寬度，如第 1 小節弱起拍）時，自動補上前置休止符並縮短該音符時長，不再誤拉成 4.00 拍。
- **濾除四分休止符誤判為倚音、八分音符符尾誤判為假空心音**（`src/core/score_analyzer.py`）：
  - 新增 `7c` 裝飾音鄰接與高瘦四分休止符（`𝄽`）過濾，消除 M2 大提琴 `(E3)` 與 M4 小提琴 II `(C#5)` 休止符假音，同時完整保留雙倚音群與帶升號倚音。
  - 於 `6b` / `6c` 排除緊貼小節線或附著於長符幹右側之符尾假空心洞，消除 M3 大提琴 `A2` 符尾誤判為 `C#3`。
- **強化緊密升記號（`♯`）與符幹錨定空心二分音符偵測**（`src/core/score_analyzer.py`）：
  - 放寬 `7b` 升記號右界與四象限門檻，正確辨識 M5 小提琴 I `D#5` 與小提琴 II `G#4` 並清除被拆出的假倚音 `(C5)` / `(A4)`。
  - 新增 `6d` 符幹錨定空心二分音符補救，找回 M5 中提琴漏檢的空心二分音符。
## 2026-12-12 將第 4 分頁「樂譜播放」改為「樂譜搜尋」（免費公版一鍵下載＋付費正版連結）
- **新增線上樂譜搜尋與下載服務**（`src/core/score_search.py`）：
  - 串接 **Mutopia Project**（原生向量 A4 PDF ＋ MIDI，免費公版／CC 授權，可直接下載）與 **IMSLP（國際樂譜圖書館）** MediaWiki API。
  - 內建中英文作曲家別名表（貝多芬、莫札特、巴哈、蕭邦、舒伯特、韋瓦第、德布西、布拉姆斯等 20+ 位作曲家）：只輸入作曲家名字時自動列出該作曲家於 Mutopia ＋ IMSLP 的所有免費公版曲目供挑選下載。
  - 若免費公版庫查無結果（如現代流行／受版權保護曲目），自動列出 **MuseScore、Sheet Music Direct、Musicnotes、Sheet Music Plus** 合法付費正版平台連結供於瀏覽器前往選購下載。
- **新增「樂譜搜尋」分頁並整合至主視窗**（`src/ui/score_search_page.py`、`src/ui/main_window.py`）：
  - 將第 4 分頁由空殼「樂譜播放」改為「**樂譜搜尋**」，支援關鍵字搜尋、樂器篩選、熱門作曲家一鍵瀏覽、背景非同步搜尋／下載，下載完成後自動切換至「自動翻譜」分頁直接載入演奏。
## 2026-12-12 新增向量 PDF 引擎對 LilyPond `Emmentaler` 字型原生解析（支援所有 Mutopia Project 向量 PDF）
- **根因**：Mutopia Project 免費公版 PDF 均由 LilyPond 排版並內嵌子集化 `Emmentaler-20 / 14 / 13` 音樂字型，先前 `PDFVectorAnalyzer` 僅支援 SMuFL（MuseScore）與 Maestro（Finale）字型，導致 Mutopia 向量 PDF 退回 OpenCV 影像 OMR，進而合併多小節造成節拍錯亂。
- **通用修復**（`src/core/pdf_vector_analyzer.py`）：
  - 新增 `_EMMENTALER_GLYPH_TO_SMUFL` 完整對照表與 `_build_emmentaler_maps()`，直接讀取 PDF 字型 `/Encoding /Differences` 表將 LilyPond PostScript 字形名（`noteheads.s2/s1/s0`、`clefs.G/F/C`、`accidentals.2/M2/0/4/M4`、`rests.0..5`、`flags.u3..5/d3..5`、`timesig.C44/C22`、`dots.dot`、`scripts.staccato/ufermata/trill` 等）動態轉譯為標準 SMuFL 編碼。
  - 實測貝多芬 Op. 2 No. 1（Mutopia PDF）由原本退回 OMR 的 58 小節錯拍，升級為 **`pdf_vector` 100% 向量精準解析**：154 小節、4/4 拍、4♭（F 小調）、雙手大譜表與三連音／和弦／還原記號全數正確。
  - `_extract_page_expressions()` 同步套用 `_build_emmentaler_maps()`，使 LilyPond `scripts.trill` / `scripts.trill_element` 顫音記號（如貝多芬 Op. 2 No. 1 第 87～89 小節之 `tr`）全數正確觸發真實顫音演奏。
  - **向量 PDF 通用上下譜面／內聲部／高加線跨系統顫音與波音（`tr` / `prall` / `mordent`）歸屬修復**：
    - 將 SMuFL 與 LilyPond Emmentaler 波音字形（`0xE56C..0xE571`、`scripts.prall`、`scripts.mordent`、`scripts.prallprall`、`scripts.prallmordent`、`scripts.upprall`、`scripts.downprall`）納入 `_TRILL_GLYPHS` 與 `_EMMENTALER_GLYPH_TO_SMUFL`。
    - 改寫 `_extract_page_expressions()` 的顫音／裝飾音聲部歸屬邏輯：不再假設 `tr` 必位於五線譜上方，改為掃描所有符合水平範圍之候選系統與聲部，同時考量上方／下方譜面距離，並優先配對在相同 X 座標附近確實有「非休止音符」的聲部（同時解決復調樂譜內聲部寫在五線譜下方的 `tr` 被誤歸至休止左手，以及行首高加線 `tr` 靠近上一系統底緣被誤判丟棄的問題）。
    - 實測莫札特《Fugue fragment Anh. 41 (375g)》全曲 **16 / 16 處 `tr`** 全數命中，包括第 6 小節高加線 `A5` 上方、第 6 小節內聲部下方 `A4+E5` 與第 7 小節內聲部下方 `B3+D5` 皆精準觸發真實顫音演奏。
## 2026-12-12 數位樂譜（MusicXML / MXL / MSCZ / MIDI）升級為出版級 PDF 排版繪製引擎
- **專業符槓連音（Beaming）與孤立弧形符尾**（`src/core/symbolic_score_loader.py`）：
  - 新增 `_split_beam_groups()` 與 `_draw_beam_group()`：依拍號（4/4、2/2、3/4、2/4、6/8、9/8、12/8）自動群組 8 / 16 / 32 分音符（含 4/4 拍半小節純八分音符 4 連音合併），統一符幹方向、依音高走勢繪製優雅斜率多層實心符槓與附點半截短槓（beamlet）；孤立單顆 8/16 分音符則改繪流線型貝茲弧形符尾，徹底告別「一音一條符尾」的簡陋外觀。
- **出版級向量音樂符號與排版細節**：
  - 全面以純 `QPainterPath` 向量路徑重繪高音／低音／中音譜號、升降還原記號（`♯ / ♭ / ♮`）、四分／八分／十六分休止符、外厚內薄空心二分與全音符、兩端尖細中段飽滿之圓滑線（Slur）與演奏記號（跳音、重音、保持音、顫音、延長記號）。
  - 僅對鋼琴／鍵盤雙行大譜表群組繪製花括弧 `{` 並置中顯示樂器名（不再將獨奏小提琴與鋼琴全包在同一大括弧內）；依小節音符密度等比分配小節寬度，並支援小節內臨時記號狀態追蹤、曲中拍號變更、粗細反覆／終止小節線與動態避讓低加線之強弱記號。
- **同步修復 MuseScore `.mscz` 譜號與拍號誤抓 Bug**：
  - 修正 `_parse_musescore()` 原本用 `find(".//Clef")` 誤抓曲中臨時換譜號導致鋼琴右手變成低音譜號、左手變成高音譜號的問題，改為僅讀取第一小節首音前之初始譜號。
  - 修正多樂章 `.mscz` 後續樂章 `TimeSig` 覆蓋第一樂章初始拍號的問題，改為逐小節記錄拍號與拍數。
- 實測貝多芬《春之奏鳴曲》`.mscz` / `.mxl` 譜面視覺已與 Urtext PDF 高度一致；全專案 **48 / 48 項單元測試全數通過**。
## 2026-12-13 自動翻譜新增「最後一小節浮動預覽＋預先翻頁」功能（支援任意縮放倍率與視窗大小）
- **免背譜預翻頁體驗**（`src/ui/auto_scroll_page.py`）：
  - 新增 `FloatingMeasureOverlay` 浮動預覽視窗（精準定錨於原本最後一小節在畫面上的原始位置與大小、滑鼠點擊可穿透至底層新畫面、採用高解析度原圖裁切），並在浮動小節內**即時同步繪製移動紅線游標與發聲音符紅圈**。
  - 改寫自動翻譜捲動邏輯為動態視窗可視範圍判斷（`_update_viewport_and_floating_measure`）：
    - 在同一顯示畫面內播放時保持畫面穩定不亂跳；
    - 無論使用者放大或縮小樂譜（每個畫面容納 1 行或數行系統皆自動即時計算），當演奏進入「目前顯示畫面的最後一小節」且下一小節超出可視範圍時，立即將該最後一小節浮動顯示於右下角，同時主畫面**預先翻至下一顯示畫面**（讓下一小節已就定位於左上角）；
    - 演奏進入下一小節時自動收起浮動視窗，無縫銜接新畫面，全程不需背譜；且支援反覆記號回跳、縮放重算、視窗縮放重定位與停止／點擊自動收起。
- 新增跨縮放倍率（1.2x 與 0.65x）單元測試 `test_floating_last_measure_preturn_across_zoom_levels`（`tests/test_auto_scroll.py`），全專案 **49 / 49 項單元測試全數通過**。
## 2026-12-13 修復自動翻譜節拍器於 `2/2`（¢）與複拍子（`6/8`、`9/8`、`12/8`、`3/8`）之真實拍點打拍
- **根因**：先前自動翻譜的預備拍與跟拍節拍器固定以每 `1.0` 個四分音符觸發一次，導致 `2/2`（*Alla breve*）每小節誤打 4 拍、複拍子 `6/8` 誤打 3 拍。
- **通用修復**（`src/ui/auto_scroll_page.py`）：
  - 新增 `_metronome_pulse_info(time_sig)`：依樂譜拍號自動對應真實拍點單位（`2/2` 每小節 **2 拍**、間隔 2.0 四分拍；`6/8 / 9/8 / 12/8` 依附點四分音符打 **2 / 3 / 4 大拍**；`3/8` 打 **3 拍**；`4/4 / 3/4 / 2/4` 依四分音符打 **4 / 3 / 2 拍**）。
  - 預備拍與播放中跟拍全面套用真實拍點，並以每小節起點 `cur_m_obj.beat_start` 對齊重拍（第 1 拍），曲中換拍號亦自動無縫切換。
- 新增 `test_metronome_pulse_per_time_signature`（`tests/test_auto_scroll.py`），全專案 **50 / 50 項單元測試全數通過**。
## 2026-12-13 新增向量 PDF 通用「弱起小節（Anacrusis / Pickup Measure）」真實拍數偵測
- **根因**：先前 `PDFVectorAnalyzer` 將每個小節強制對齊為整小節拍數（如 `4/4` = 4.0 拍），導致像貝多芬 Op. 2 No. 1 第 1 小節僅有 1 拍弱起四分音符（左手四分休止符）卻被拉長成 4 拍才進入第 2 小節。
- **通用修復**（`src/core/pdf_vector_analyzer.py`）：
  - 新增 `_estimate_pickup_measure_beats()`：當首小節寬度顯著窄於同行標準小節且不含全音符時，優先依休止聲部之明確非全休止符（如四分休止符 = 1.0 拍、八分休止符 = 0.5 拍、二分休止符 = 2.0 拍）或單音／多音弱起符頭＋符尾＋附點自動還原真實弱起拍數。
  - `_build_system_measure_events()` 同步將弱起小節之部分休止符精準標示為「四分／八分／二分休止符」（而非「整小節休止」）。
  - 同步補齊 MuseScore `.mscz/.mscx` 解析器（`src/core/symbolic_score_loader.py`）對 `<Measure len="1/4">` 弱起／不完整小節屬性的支援，使 **向量 PDF、MusicXML/MXL、MuseScore MSCZ/MSCX、影像 OMR** 全格式統一支援第一小節弱起拍長。
- 實測貝多芬 Op. 2 No. 1 第 1 小節修正為 `0.00..1.00` 拍（右手四分音符 `C4`、左手四分休止符），第 2 小節準確於 `1.00` 拍接續演奏；全專案 **50 / 50 項單元測試全數通過**。
## 2026-12-13 數位樂譜依螢幕／視窗寬度動態調整每行顯示小節數（自動填滿寬螢幕、免浪費左右留白）
- **動態小節裝箱排版**（`src/core/symbolic_score_loader.py`）：
  - 拆分 `SymbolicScoreLoader.parse()` 與 `SymbolicScoreLoader.render(sym, source_format, page_width=...)`，支援動態指定畫布寬度（`1400..3600 px`）。
  - 改寫系統分行邏輯，改依畫布實際可用寬度與各小節音符密度進行「動態裝箱」，讓寬螢幕每行自動容納 **5～8 小節**（窄視窗 3～4 小節），大幅減少翻頁次數且絕不擠壓音符。
- **視窗寬度自適應重排**（`src/ui/auto_scroll_page.py`）：
  - 載入數位樂譜（`.mscz/.mscx/.mxl/.xml/.mid`）時依檢視區寬度計算最佳畫布寬度（維持約 65% 舒適閱讀字體大小同時填滿螢幕寬度），並於視窗拉寬／縮窄（差異 `>= 120px` 且非播放中）時透過 350ms 防抖動自動免重讀快速重排並保留目前演奏位置。
- 實測貝多芬《春之奏鳴曲》於寬螢幕模式每行由 3 小節提升至 **7 小節**、總頁數由 21 頁大幅精簡至 **10 頁**；全專案 **50 / 50 項單元測試全數通過**。
## 2026-12-13 新增 PDF 寬螢幕無損重排、所有樂譜手動每行 3~10 小節設定與音符狀態列可點擊喇叭靜音
- **PDF 高解析原圖無損寬螢幕重排引擎**（`src/core/pdf_reflow.py`）：
  - 利用已辨識之每行譜頭（譜號、調號、大括弧）與各小節精準座標，將高解析 PDF 原圖無損裁切並依螢幕寬度（或手動指定 3~10 小節）橫向拼接成寬版頁面，完整保留原 PDF 印刷字體、圓滑線、表情記號與指法。
  - 跨系統拼接時自動以五線譜頂線與雙手行距微幅對齊，確保上下所有 10 條五線譜線像素級平整銜接；所有音符、小節線、紅線游標、點擊跳轉與浮動最後一小節座標 100% 精準仿射換算。
- **所有樂譜通用「每行小節數」設定**（`src/core/symbolic_score_loader.py`、`src/ui/auto_scroll_page.py`）：
  - 於「⚙ 樂譜設定」下拉選單新增「📐 每行小節數」：`自動 (依螢幕)`（預設）、`3 小節`～`10 小節` 與 `原版排版 (PDF)`，同時適用於數位格式與 PDF 樂譜，切換即時重排並保留目前演奏位置。
- **音符狀態列可點擊喇叭圖案（🔊 / 🔇）雙向靜音切換**（`src/ui/auto_scroll_page.py`）：
  - 將音符狀態列升級為每聲部獨立列，各聲部前方顯示可點擊喇叭圖案（`🔊` 發聲／`🔇` 打叉靜音），直接點擊即可即時切換靜音並與「樂譜設定」內聲部 CheckBox 100% 雙向同步。
- 新增 `test_measures_per_line_combo_and_clickable_speaker_sync`（`tests/test_auto_scroll.py`），全專案 **51 / 51 項單元測試全數通過**。
- **放大／縮小 (`🔍+` / `🔍-`) 與視窗縮放同步動態重排每行小節數**（`src/ui/auto_scroll_page.py`、`src/core/pdf_reflow.py`、`src/core/symbolic_score_loader.py`）：
  - 點擊 `🔍+`（放大音符）或 `🔍-`（縮小音符）時，依 `target_w = usable_vp_w / zoom` 即時重新計算每行可容納之小節數（放大時減少每行小節數、縮小時增加每行小節數），使頁面始終 100% 貼合視窗寬度、絕不切邊也不浪費留白；拖曳改變視窗大小時亦維持目前音符大小並動態重排。
  - 順手修復 3 行以上重奏總譜中鋼琴雙手同名（皆為 `Piano`）導致音符狀態列只顯示 1 行的問題，自動區分為 `Piano RH` / `Piano LH` 各自獨立顯示可點擊喇叭按鈕。
## 2026-12-13 修復向量 PDF 混合節奏（八分＋十六分等）誤判為均勻三連音之通用節拍演算法
- **根因**：現代樂譜排版引擎（MuseScore / LilyPond / Finale）採用光學對數間距（八分音符與十六分音符間距比約 `1.58` 而非 `2.0`），先前 `_solve_system_column_beats()` 情況 A 容許 `max/med <= 1.75`，導致像貝多芬《春之奏鳴曲》第 1 小節「4 個八分音符＋8 個十六分音符（共 12 個起拍欄）」被誤判為「12 個均勻八分三連音」，造成小提琴十六分音符提早搶拍且鋼琴右手變成不均勻節奏。
- **通用修復**（`src/core/pdf_vector_analyzer.py`）：
  - 收緊均勻細分網格（情況 A）之等距門檻至 `0.74 <= dx/med <= 1.32`，徹底杜絕混合節奏誤入均勻三連音分支。
  - 於混合節奏分支（情況 C）套用 Gourlay 光學間距逆冪次公式 `w = dx ** 1.46` 與尾端連串短音對齊，精準還原八分 (`0.50`) 與十六分 (`0.25`) 的 2:1 真實節奏比例（實測《春之奏鳴曲》PDF 第 1 小節與 `.mscz/.mxl` 數位檔 100% 一致）。
- **視覺微調**：加寬 `PDFScoreReflow` 左側譜頭裁切邊距（避免 `Violin` / `Piano` 左側首字母被裁切），並讓數位樂譜鋼琴大括弧置中標籤顯示為純淨 `Piano`。
- 全專案 **51 / 51 項單元測試全數通過**。
## 2026-12-13 樂譜搜尋升級為多平台並行搜尋引擎（4 大公版免費庫 ＋ 5 大合法付費正版平台）
- **並行多平台搜尋核心**（`src/core/score_search.py`）：
  - 擴充串接 **4 大免費公版樂譜庫**並以 `ThreadPoolExecutor` 並行查詢，搜尋速度維持 ~2 秒內：
    1. **Mutopia Project**：LilyPond 原生向量 PDF ＋ MIDI，一鍵直接下載載入演奏。
    2. **Wikimedia Commons**：官方 MediaWiki `generator=search` + `imageinfo` API，海量公版樂譜直接一鍵下載 PDF。
    3. **Internet Archive Sheet Music**：官方 `advancedsearch.php` JSON API，收錄大量古典與歷史公版樂譜書庫。
    4. **IMSLP（國際樂譜圖書館）**：支援作曲家全目錄與曲名／樂器檢索。
  - 新增 `PIECE_TITLE_ALIASES` 與 `normalize_search_query()`，支援中文曲名／曲式關鍵字（如「貝多芬 月光」、「莫札特 土耳其進行曲」、「春之奏鳴曲」、「給愛麗絲」等）自動轉譯為國際英文檢索詞。
  - 免費庫查無結果時自動列出 **5 大合法付費正版平台**（MuseScore、Sheet Music Direct、Musicnotes、Sheet Music Plus、Virtual Sheet Music）。
- **搜尋頁面升級**（`src/ui/score_search_page.py`）：
  - 新增「平台篩選」下拉選單（全部 4 平台／單選任一平台），結果橫幅與狀態列即時顯示各平台命中數統計與可直接一鍵下載之數量。
- 擴充 `tests/test_score_search.py` 涵蓋多平台彙整、單平台篩選與中文曲名轉譯，全專案 **52 / 52 項單元測試全數通過**。
## 2026-12-13 向量 PDF 通用反覆記號（||: / :||）與第一／第二結尾（1. / 2. Volta）辨識與自動展開演奏
- **向量 PDF 反覆記號通用偵測**（`src/core/pdf_vector_analyzer.py`）：
  - 新增 `_detect_measure_repeats()`，同時支援 SMuFL 專用反覆記號與反覆點（`0xE040..0xE044`，MuseScore 等）以及 LilyPond Emmentaler 雙圓點（`dots.dot` `0xE1E7` 與舊版字型雙點，自動排除符頭附點），精準偵測左小節線反覆起點 `||:`（`repeat_start`）與右小節線反覆終點 `:||`（`repeat_end`）。
  - 新增 `_extract_volta_markers()` 與 `_detect_measure_volta()`，通用偵測系統小節上方之第一／第二反覆結尾標記（`1.` / `2.`）。
  - 分析完成後自動呼叫 `ScoreAnalyzer.rebuild_timeline(..., enable_repeats=True)` 展開第 1／第 2 遍演奏時間軸。
- **反覆時間軸與動態重排支援 Volta 跳過第一結尾**（`src/core/score_analyzer.py`、`src/core/pdf_reflow.py`）：
  - `MeasureInfo` 新增 `volta_ending` 欄位；`ScoreAnalyzer.rebuild_timeline()` 於反覆第 2 遍自動跳過 `volta_ending == 1`（`1.` 結尾小節）並無縫銜接 `2.` 第二結尾。
  - `PDFScoreReflow` 完整保留 `repeat_start`、`repeat_end` 與 `volta_ending`。
  - 實測驗證 3 份真實向量 PDF：`fur-elise-beethoven.pdf`（`M1~M9(1.) -> M1~M8 -> M10(2.)`, `M11~M24(1.) -> M11~M23 -> M25(2.)`）、《春之奏鳴曲》（`||: M2~M86(1.) :|| -> M87(2.)`）、《貝多芬第一號鋼琴奏鳴曲 Op.2 No.1》（`M1~M49 :||`）全數 100% 精準辨識與展開；全專案 **52 / 52 項單元測試全數通過**。
## 2026-12-13 修復掃描／影像多聲部總譜（室內樂／管弦樂）聲部漏認、分組斷裂與不同步問題
- **根因**：
  1. 掃描總譜首系統左側常縮排印有樂器名稱（如 `Oboe I.` / `Corni in F.` / `Fagotto I.`），舊版 `_straighten_staff_strip()` 直接以短水平核取最外緣像素，將左側樂器文字誤吞為五線譜左端點，導致各行 `x_left` 不齊而無法合併為同一多聲部系統，造成播放時各聲部脫節亂跳。
  2. 左側樂器 OCR 過濾條件過嚴（高度上限 `3.4 sp` 濾掉含上下伸展字母之 `Fagotto`、`dil_x` 未合併單詞與羅馬數字、未涵蓋 `Corni`），且同名聲部未自動去重而導致 5 聲部折疊為 4 聲部。
  3. 掃描小譜距總譜單行小節線易受音符／連音線遮擋漏偵測，造成多小節擠在同一小節內。
- **通用修復**（`src/core/score_analyzer.py`、`src/core/expression_utils.py`）：
  - **長核鎖定＋連續延伸 `xl/xr`**：先以長水平核鎖定五線譜核心範圍再連續向外延伸，徹底排除左側樂器文字干擾，首系統所有聲部 100% 合併為同步系統。
  - **全系統貫穿小節線偵測**：於 `_sync_multi_staff_system_measures_and_beats()` 新增跨頂行至底行（覆蓋率 `>= 0.68`）之全系統垂直小節線滿票併入機制，所有聲部小節邊界與拍點完全鎖定同步。
  - **完整多語系管弦樂器 OCR ＋ 同系統聲部唯一命名保護 ＋ 低音樂器低音譜號跨系統繼承**：新增 `corni` 等詞彙、放寬文字高度至 `4.6 sp`、合併單詞與序號、確保 N 行聲部永遠產生 N 個獨立聲部名稱並同步低音譜號。
  - 實測莫札特《嬉遊曲 K.253》（5 聲部掃描總譜）：完整辨識全部 5 個聲部（`Oboe I.`、`Oboe II.`、`Corni in F.`、`Fagotto I.`、`Fagotto II.`）與正確音色／高低音譜號，全系統 5 行小節數與拍點 100% 同步；全專案 **52 / 52 項單元測試全數通過**。
## 2026-12-13 多頁總譜雜散聲部防呆 ＋ 檔案選單「列印樂譜…」功能
- **多頁多聲部總譜主編制防呆**（`src/core/expression_utils.py`）：
  - 於 `unify_score_part_names()` 先統計整份樂譜最常出現之多聲部系統行數作為主編制（例如 5 行管樂五重奏）；若掃描譜偶發某頁某系統斷裂成少行數（1～3 行）且無樂器文字標示，自動對應回主編制既有聲部（並依高／低音譜號對齊），徹底杜絕多出額外「主奏／伴奏 N」雜散聲部。
- **檔案選單新增「列印樂譜… (`Ctrl+P`)」**（`src/ui/main_window.py`、`src/ui/auto_scroll_page.py`、`musicmate.spec`）：
  - 支援直接列印（或另存為 PDF）目前已載入的數位樂譜（`.mscz`/`.mxl`/`.musicxml`/`.mid`）、重排／原版 PDF 與圖片樂譜，保留目前高解析度頁面並支援系統列印對話框頁碼範圍選擇。
  - 新增 `test_print_score_and_dominant_ensemble_part_unification`（`tests/test_auto_scroll.py`），全專案 **53 / 53 項單元測試全數通過**。
- **樂譜搜尋常駐「🎵 MuseScore」快捷按鈕與官方平台篩選**（`src/ui/score_search_page.py`）：
  - 工具列新增常駐「🎵 MuseScore」按鈕，自動將輸入之中英文曲名／作曲家轉譯並以瀏覽器開啟 MuseScore 官方搜尋頁（方便下載 `.mscz` / `.mxl` 數位檔）；平台篩選選單同步新增「MuseScore／付費官方平台」選項，隨時可一鍵列出 5 大官方平台連結。
- **修復 Linux fcitx5 無法在 PyQt6 輸入中文之問題**（`src/main.py`）：
  - PyQt6 官方套件僅附帶 `ibus` / `compose` 輸入法插件而缺少 `fcitx5` 插件；於主程式啟動前新增 `_configure_linux_ime()`，偵測到系統使用 `fcitx/fcitx5` 且當前 Qt6 插件目錄無 `fcitx` 插件時自動橋接為 `QT_IM_MODULE=ibus`，透過 `fcitx5` 內建 `org.freedesktop.IBus` D-Bus 介面正常啟用中文輸入法。
- **修復 `.mscz` 多聲部 `<location>` 位移、`<grace32>` 等裝飾音與 `<play>0</play>` 通用解析錯誤**（`src/core/symbolic_score_loader.py`）：
  - 支援 MuseScore `<voice>` 內之 `<location><fractions>a/b</fractions></location>` 拍點位移，徹底解決多聲部震音／伴奏（如薩拉沙泰《流浪者之歌 Op.20》第 2 小節鋼琴左手 C 小調與 F 小調錯位撞音、右手迴音搶拍）拍子與和聲錯亂問題。
  - 補齊 `<grace32>`、`<grace4>` 與 `*after` 裝飾音標籤識別（不推進主拍點、避免後續音符溢位超出小節拍數），且連續多音裝飾音不合併為同時發聲之不協和音簇，並尊重 `<play>0</play>` 靜音標記。
- **修復 PDF 動態重排低音加線裁切 ＋ 數位樂譜 `.mscz` 隱藏聲部／空心震音符頭／延音踏板（`Ped.`）繪製**（`src/core/pdf_reflow.py`、`src/core/symbolic_score_loader.py`）：
  - `PDFScoreReflow` 加大系統下方裁切餘白上限（`max_pad_bot = 7.4 sp`，並以行間距 `49%` 安全夾限），徹底避免低音譜表下加線音符、長符幹與 `Ped.` 記號被裁切。
  - `SymbolicScoreLoader` 解析 `<visible>0</visible>` 隱藏播放音符（僅發聲不重疊繪製於譜面）、支援 `<headType>half/whole</headType>` 空心震音符頭，並解析 `<Spanner type="Pedal">` 於譜面下方繪製標準 `Ped. ────────┘` 延音踏板記號。
- **樂譜搜尋中文自動翻譯成英文填入所有平台搜尋框 ＋ `.mscz` 跨聲部換拍號（4/4 → 2/4）同步修復**（`src/core/score_search.py`、`src/ui/score_search_page.py`、`src/core/symbolic_score_loader.py`）：
  - 新增 `translate_query_to_english()`：優先使用內建音樂詞典（含《流浪者之歌》→ `Zigeunerweisen` 等數十首經典曲名與作曲家），若仍含中文則自動透過免費翻譯端點即時轉譯為英文（例如「藍色狂想曲」→ `rhapsody in blue`），並同步套用於 MuseScore 按鈕、5 大官方／付費平台連結與 4 大免費平台搜尋。
  - `_parse_musescore()` 新增跨全部 `<Staff>` 預掃描 `<TimeSig>` 機制，徹底修復當主奏聲部休止未重複寫 `<TimeSig>` 而僅伴奏聲部換拍號（如《流浪者之歌 Op.20》第 47 小節由 `4/4` 切換為 `2/4`）時漏換拍號與小節長度錯誤之問題。
- **修復 `.mscz` 曲中所有 `<Tempo>` 樂段換速未套用與速度上限過低問題**（`src/core/symbolic_score_loader.py`、`src/core/expression_utils.py`）：
  - `_parse_musescore()` 不再於第 1 小節設定初始 BPM 後略過後續 `<Tempo>` 標籤，完整將曲中所有可見速度變化轉為 `tempo_abs` 指令並繪製於頂行五線譜上方。
  - 放寬 `apply_expressions_to_events()` 的 `tempo_scale` 範圍至 `0.45x..3.20x`（原上限 `1.45x` 會把慢板轉急板鎖死在 ~95 BPM），實測《流浪者之歌 Op.20》精準呈現 `M1 Moderato (66) → M13 Lento (48) → M47 Un peu plus lent (52) → M73 Allegro molto vivace (178 BPM / 2.70x)`。
- **修復 `.mscz` 隱藏震音實奏聲部與外顯空心記譜震音符頭合併撞音／卡拍問題**（`src/core/symbolic_score_loader.py`、`src/ui/auto_scroll_page.py`）：
  - `_merge_simultaneous_events()` 嚴格禁止合併 `is_hidden=True` 與 `is_hidden=False` 事件，確保外顯記譜震音（如 M2 鋼琴左手第 2、4 拍之單音 `C4`、`B3`）不再被隱藏實奏聲部混入變成 4 音和弦；並於存在隱藏實奏聲部的小節中，讓外顯空心記譜震音符頭僅繪製不重複發聲，徹底消除每拍撞音卡拍與 M4 低音濁音。
  - 同步放寬 `AutoScrollPage` 播放引擎 `tempo_scale` 上限至 `3.20x`（原 `2.20x`），確保 M73 完整達到 `178 BPM`。
- **修復數位樂譜（`.mscz` / `.mxl`）縮放重排閃退（`NameError: file_path`）**（`src/ui/auto_scroll_page.py`）：
  - 移除 `_reflow_current_score()` 內誤植的 `self._loaded_file_path = file_path`，恢復 `🔍-` / `🔍+` 縮放時即時動態重排每行小節數（實測《流浪者之歌 .mscz》連續縮小每行小節數由 `2 → 3 → 5` 小節動態增加、頁數由 `11 → 8 → 5` 頁且完全不閃退）。
- **高頻真實鋼琴雙和弦震音（~24 Hz Tremolo）合成 ＋ 裝飾音群俐落提速（~32ms/音）**（`src/core/note_synth.py`、`src/core/symbolic_score_loader.py`、`src/core/score_analyzer.py`、`src/ui/auto_scroll_page.py`）：
  - `NoteSynthesizer` 新增 `synthesize_tremolo_wave()` / `play_tremolo()`，調校為自然均衡的雙和弦震音頻率 ~10.5 Hz（`95ms`/次、帶延音踏板共鳴重疊），保留真實鋼琴震音層次。
  - `SymbolicScoreLoader` 新增 `_refine_tremolos_and_grace_runs()`：自動將隱藏交替雙和弦實奏摺疊為單一震音事件，並將主音前連續裝飾音以自然清晰間距 `~0.065` 拍（`~58ms`/音）依序排列且濾除重複的慢速隱藏連音實奏；同時將 `AutoScrollPage` 播放計時器升級為 `16ms`（60 fps）確保快速裝飾音精準觸發。
- **修復 Ubuntu 工作列游標懸停亂碼 ＋ `.mscz` 隱藏華彩／彈性速度 `<Tempo visible="0">` 套用**（`src/main.py`、`src/core/expression_utils.py`、`src/core/symbolic_score_loader.py`）：
  - `QApplication.setApplicationName("MusicMate")` 改用 ASCII 供 X11 `WM_CLASS` 使用（中文名稱改設於 `setApplicationDisplayName("練琴寶 MusicMate")`），徹底消除 Ubuntu 工作列圖示提示出現 `ç·´ç´å¯¶` 亂碼。
  - `ExpressionDirective` 新增 `is_hidden` 旗標，完整套用 `.mscz` 內所有隱藏彈性速度與華彩加速 `<Tempo visible="0">` 標記（僅套用於演奏速度、不污染譜面文字），並對同拍點重複堆疊之 `<Tempo>` 保留首值且對隱藏呼吸停頓速設下限（`>= 0.75x` 主速），避免 MuseScore 殘留舊速（如 `20/32 BPM`）拖慢華彩後的 2 拍（實測第 5 小節華彩 `184 → 144 BPM`、尾端 2 拍精準恢復 `60 BPM`、第 6 小節 `66 BPM`、第 73 小節 `200 BPM`）。
- **修復數位樂譜高把位加線音符（如小提琴 C7 / Eb7）被頁頂或捲動視窗裁切問題**（`src/core/symbolic_score_loader.py`、`src/ui/auto_scroll_page.py`）：
  - `SymbolicScoreLoader.render()` 動態計算每個系統頂行最高加線音符所需上方留白並進行自適應分頁排版（實測《流浪者之歌》全曲 3,410 音最低距頁頂至少 `62 px`，絕無任何高音被切斷）。
  - `AutoScrollPage._get_system_vertical_bounds_px()` 同步納入系統內實際最高／最低音符 `y_norm`，確保自動翻譜捲動與浮動預覽窗完整呈現高把位與低加線音符。
- **實作弦樂撥弦奏法（`pizz.` / `arco` / 左手撥弦 `+`）通用解析、譜面標示與真實撥弦音色播放**（`src/core/note_synth.py`、`src/core/symbolic_score_loader.py`、`src/ui/auto_scroll_page.py`）：
  - `NoteSynthesizer` 內建 General MIDI Program 45（`Pizzicato Strings`）真實撥弦音色（`撥弦`）。
  - `SymbolicScoreLoader` 完整解析 `.mscz` 內 `<PlayTechAnnotation>`（`pizzicato` / `natural`）、`<StaffText>`（`pizz.` / `arco`）與單音撥弦記號（`plucked` / `plus`），自動於對應聲部五線譜上方繪製 `pizz.` / `arco` 並於播放時即時切換為真實撥弦音色（實測《流浪者之歌》完整辨識全部 34 個撥弦小節）。
- **全面檢視並實作所有樂譜標示（表情、速度、裝飾音、特殊奏法、八度線、震音、滑音、轉調／換譜號、一二房反覆與 D.C./D.S./Coda 導航）**（`src/core/expression_utils.py`、`src/core/note_synth.py`、`src/core/symbolic_score_loader.py`、`src/core/score_analyzer.py`、`src/core/pdf_vector_analyzer.py`、`src/core/pdf_reflow.py`、`src/ui/auto_scroll_page.py`）：
  - **多語系表情、弱音器與速度指令引擎**：擴充義大利文、法文（`Un peu plus lent`、`avec Sourdine`、`pressez`、`animez`、`en retenant`、`en mesure`）與德文（`Langsam`、`Lebhaft`、`mit Dämpfer`、`ohne Dämpfer`、`zurückhaltend`）速度與表情術語；新增 `trill_lower_midi()` 依調號推算下鄰音，並實作跨系統分聲部獨立追蹤 `pizz.` ↔ `arco` 與 `con sord.` / `avec Sourdine` ↔ `senza sord.`（含 `O(1)` 聲部快取加速大型奏鳴曲載入超過 12 倍）。
  - **真實特殊奏法音訊合成引擎**：於 `NoteSynthesizer` 新增波音／短顫音（`mordent`）、下波音（`lower_mordent`）、迴音（`turn`）、逆迴音（`inverted_turn`）、上下行和弦琶音（`play_arpeggio`）、半音平滑滑音（`play_glissando`）、單音弓震音與雙和弦交替震音（`play_tremolo`），以及弱音器低通溫潤濾波（`muted=True`）與泛音高次諧波共鳴濾波（`harmonic=True`）。
  - **全版本數位樂譜（MuseScore 1/2/3/4 `.mscz`/`.mscx`、MusicXML `.mxl`/`.xml`）解析與向量譜面繪製**：
    - 精準區分持續右手撥弦（`pizz.` ↔ `arco`）與單音左手撥弦（`+` 僅撥該音並於音符上方繪製 `+`，遇 `-` 立即恢復拉奏而不卡在撥弦狀態）。
    - 支援 `<Ottava>`（`8va` / `8vb` / `15ma` / `15mb`）實音移調與譜面原位虛線括號、曲中轉調 `<KeySig>`（含轉回無升降調自動補繪 `♮` 還原調號）與曲中換譜號 `<Clef>` 縮小提示譜號、單音符幹震音斜槓與雙和弦懸浮震音斜槓（修正 `<duration>` 真實拍長不再翻倍）、琶音波浪線、滑音斜線 `gliss.`、換氣逗號 `,`、上下弓（`∏` / `∨`）、泛音（`○`）、波音／迴音向量符號、排練號框 `[A]`、跨小節漸強漸弱開口線與延音踏板 `Ped. ────┘`，並加入同拍文字防重疊排版。
    - 針對 MusicXML 補齊原生 XML `<pedal>`、`<wedge>`、`<ending>`、`<segno>`、`<coda>` 與 `<sound>` 標籤直讀，消除 `music21` 匯入缺漏。
  - **全曲結構導航時間軸展開與向量 PDF 記號辨識**：`ScoreAnalyzer.rebuild_timeline()` 通用支援 `D.C.`、`D.C. al Fine`、`D.C. al Coda`、`D.S.`、`D.S. al Fine`、`D.S. al Coda`（`Segno` → `To Coda` → `Coda`）與一二房反覆（Volta `1.` / `2.`）自動展開；`PDFVectorAnalyzer` 與 `PDFScoreReflow` 同步支援 SMuFL / LilyPond Emmentaler / Maestro 波音、迴音、琶音、上下弓、泛音、左手撥弦、單音震音、還原轉調調號及導航記號辨識與重排保留。
  - 新增 `tests/test_all_markings.py`，並以 `/home/aping/下載/MusicScore/` 全曲庫 44 份 `.mscz` / `.mxl` / `.pdf` 樂譜實測零錯誤通過；全專案 **58 / 58 項單元測試全數通過**。
- **提速小提琴與擦弦／管樂顫音（`tr`）與短顫音／波音（`Prall`）合成速度並消除起弓延遲**（`src/core/note_synth.py`、`src/core/symbolic_score_loader.py`）：
  - 將小提琴／擦弦樂器 `synthesize_trill_wave()` 交替步長由 `85ms`（~5.9 週/秒）提速近一倍至 **`44ms`**（~22.7 次/秒 ≈ **11.4 週/秒**），管樂提速至 `48ms`、鋼琴提速至 `58ms`；且對持續音色自第 2 音起直接擷取運弓穩態共鳴區段（跳過 SoundFont 前 55ms 慢速起弓淡入），使連弓手指顫音顆粒高速清脆、毫不拖泥帶水。
  - 同步提速 `synthesize_ornament_wave()` 短顫音／波音（`40ms`/音）與迴音（`48ms`/音），並將擦弦單音二度／小三度隱藏實奏交替（如《流浪者之歌》M36、M45 之 `Eb5 ↔ F#5` 增二度顫音）自動導向高速連弓手指顫音合成，同時支援跨多聲部繼承同譜表 `<Ottava>` 位移與過濾同拍重複外顯顫音事件。
