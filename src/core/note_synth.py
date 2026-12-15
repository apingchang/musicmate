"""跨平台真實樂器 SoundFont 合成器 (NoteSynthesizer)

優先使用 TinySoundFont (C 單檔 SF2 引擎，零外部系統套件依賴) 載入 GeneralUser GS
真實取樣音色庫 (assets/soundfonts/GeneralUser-GS.sf2)，透過 pygame.mixer 立體聲播放：
- 內建 17 種真實取樣交響／管樂／打擊樂器：
  鋼琴、薩克斯風、長笛、豎笛、雙簧管、低音管、小提琴、大提琴、低音提琴、
  小號、法國號、管風琴、馬林巴、定音鼓、三角鐵、小鼓、大鼓
- 採用 2048 緩衝區防欠載、固定樂器校準增益防多音疊加破音（anti-clipping）、
  餘弦平滑起音與長尾音釋放包絡線（raised-cosine fade），徹底消除音符銜接雜音與截斷爆音
- 若 SoundFont 或 tinysoundfont 不可用，自動無縫降級為純 NumPy 波形合成
"""

from dataclasses import dataclass
from pathlib import Path
import sys
import threading
from typing import Dict, List, Optional, Tuple
import numpy as np

_audio_backend = None
try:
    import pygame
    if not pygame.mixer.get_init():
        pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)
    pygame.mixer.set_num_channels(24)
    _audio_backend = "pygame"
except Exception:
    _audio_backend = None

try:
    import tinysoundfont as _tsf
except Exception:
    _tsf = None


@dataclass(frozen=True)
class InstrumentSpec:
    """單一樂器之 SoundFont 音色與無雜音增益／尾音設定"""
    key: str
    display_name: str
    bank: int
    program: int
    gain: float = 1.0                    # 固定樂器校準增益（避免逐音峰值放大抽吸底噪與多音疊加破音）
    fixed_key: Optional[int] = None      # 無音高打擊樂器固定 GM 鼓組鍵位（如三角鐵/小鼓/大鼓）
    tail_sec: float = 0.38               # 放鍵後完整自然殘響尾音長度（秒）
    fade_out_sec: float = 0.12           # 尾端餘弦平滑收尾長度（秒），徹底消除截斷雜音
    overlap: bool = False                # 是否允許相鄰音符完全自由重疊殘響（鋼琴/馬林巴/打擊樂）
    octave_shift_above: Optional[int] = None  # 若高音譜號音符過高，自動移低八度以符合樂器真實音域


def _find_default_soundfont() -> Optional[Path]:
    """自動尋找內建 GeneralUser-GS.sf2（相容開發環境與 PyInstaller 打包環境）"""
    candidates: List[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "assets" / "soundfonts" / "GeneralUser-GS.sf2")
    root = Path(__file__).resolve().parent.parent.parent
    candidates.append(root / "assets" / "soundfonts" / "GeneralUser-GS.sf2")
    candidates.append(Path.cwd() / "assets" / "soundfonts" / "GeneralUser-GS.sf2")
    for p in candidates:
        if p.is_file():
            return p
    return None


class NoteSynthesizer:
    """跨平台真實取樣 SoundFont / NumPy 備援樂音合成播放器"""

    # 各樂器依 GeneralUser-GS 實測振幅校準固定增益，並內建樣本級餘弦釋放尾音，免除 SDL_mixer 強制切斷音軌之階梯雜音！
    INSTRUMENT_SPECS: Tuple[InstrumentSpec, ...] = (
        InstrumentSpec("piano", "鋼琴", 0, 0, gain=1.22, tail_sec=0.58, fade_out_sec=0.22, overlap=True),
        InstrumentSpec("sax", "薩克斯風", 0, 65, gain=1.42, tail_sec=0.18, fade_out_sec=0.14, overlap=True),
        InstrumentSpec("flute", "長笛", 0, 73, gain=1.20, tail_sec=0.18, fade_out_sec=0.14, overlap=True),
        InstrumentSpec("clarinet", "豎笛", 0, 71, gain=1.68, tail_sec=0.18, fade_out_sec=0.14, overlap=True),
        InstrumentSpec("oboe", "雙簧管", 0, 68, gain=1.32, tail_sec=0.18, fade_out_sec=0.14, overlap=True),
        InstrumentSpec("bassoon", "低音管", 0, 70, gain=1.68, tail_sec=0.20, fade_out_sec=0.15, overlap=True, octave_shift_above=64),
        InstrumentSpec("violin", "小提琴", 0, 40, gain=1.02, tail_sec=0.22, fade_out_sec=0.16, overlap=True),
        InstrumentSpec("viola", "中提琴", 0, 41, gain=1.06, tail_sec=0.23, fade_out_sec=0.16, overlap=True),
        InstrumentSpec("cello", "大提琴", 0, 42, gain=1.05, tail_sec=0.24, fade_out_sec=0.17, overlap=True, octave_shift_above=68),
        InstrumentSpec("contrabass", "低音提琴", 0, 43, gain=1.20, tail_sec=0.26, fade_out_sec=0.18, overlap=True, octave_shift_above=60),
        InstrumentSpec("trumpet", "小號", 0, 56, gain=0.95, tail_sec=0.18, fade_out_sec=0.14, overlap=True),
        InstrumentSpec("french_horn", "法國號", 0, 60, gain=0.88, tail_sec=0.22, fade_out_sec=0.16, overlap=True),
        InstrumentSpec("organ", "管風琴", 0, 19, gain=2.10, tail_sec=0.20, fade_out_sec=0.15, overlap=True),
        InstrumentSpec("marimba", "馬林巴", 0, 12, gain=1.65, tail_sec=0.52, fade_out_sec=0.20, overlap=True),
        InstrumentSpec("timpani", "定音鼓", 0, 47, gain=1.85, tail_sec=0.68, fade_out_sec=0.24, overlap=True, octave_shift_above=58),
        InstrumentSpec("triangle", "三角鐵", 128, 0, gain=2.20, fixed_key=81, tail_sec=0.78, fade_out_sec=0.26, overlap=True),
        InstrumentSpec("snare", "小鼓", 128, 0, gain=1.40, fixed_key=38, tail_sec=0.45, fade_out_sec=0.16, overlap=True),
        InstrumentSpec("bass_drum", "大鼓", 128, 0, gain=0.82, fixed_key=36, tail_sec=0.52, fade_out_sec=0.18, overlap=True),
    )

    TIMBRES: Dict[str, str] = {spec.display_name: spec.key for spec in INSTRUMENT_SPECS}
    _SPECS_BY_KEY: Dict[str, InstrumentSpec] = {spec.key: spec for spec in INSTRUMENT_SPECS}
    # 內建弦樂撥弦奏法專用音色 (GM Program 45: Pizzicato Strings)，由譜面 pizz./arco 自動切換
    _PIZZ_SPEC = InstrumentSpec("pizzicato", "撥弦", 0, 45, gain=1.35, tail_sec=0.45, fade_out_sec=0.18, overlap=True)
    TIMBRES["撥弦"] = "pizzicato"
    _SPECS_BY_KEY["pizzicato"] = _PIZZ_SPEC

    def __init__(self, sample_rate: int = 44100, soundfont_path: Optional[str] = None):
        self._sample_rate = sample_rate
        self._timbre = "violin"
        self._volume = 0.85
        self._enabled = True
        self._cache: Dict[Tuple[str, int, int], any] = {}
        self._active_channel = None
        self._lock = threading.Lock()

        self._tsf_synth = None
        self._sfid: Optional[int] = None
        self._sf_path: Optional[Path] = None
        self._load_soundfont(soundfont_path)

    def _load_soundfont(self, soundfont_path: Optional[str] = None):
        """載入 SoundFont (.sf2) 音色庫"""
        if _tsf is None:
            return
        sf_file = Path(soundfont_path) if soundfont_path else _find_default_soundfont()
        if sf_file is None or not sf_file.is_file():
            return
        try:
            synth = _tsf.Synth(samplerate=self._sample_rate)
            sfid = synth.sfload(str(sf_file))
            self._tsf_synth = synth
            self._sfid = sfid
            self._sf_path = sf_file
        except Exception:
            self._tsf_synth = None
            self._sfid = None
            self._sf_path = None

    @property
    def using_soundfont(self) -> bool:
        return self._tsf_synth is not None and self._sfid is not None

    @property
    def soundfont_name(self) -> str:
        return self._sf_path.name if self._sf_path is not None else "NumPy Fallback"

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool):
        self._enabled = bool(value)
        if not self._enabled:
            self.stop_all()

    @property
    def volume(self) -> float:
        return self._volume

    @volume.setter
    def volume(self, value: float):
        self._volume = max(0.0, min(1.0, float(value)))

    @property
    def timbre(self) -> str:
        return self._timbre

    @timbre.setter
    def timbre(self, name: str):
        key = self.TIMBRES.get(name, name)
        if key in self._SPECS_BY_KEY:
            if key != self._timbre:
                self.stop_all()
            self._timbre = key

    @staticmethod
    def midi_to_freq(midi_note: int, ref_a4: float = 440.0) -> float:
        """將 MIDI 編號轉為頻率 (Hz)"""
        return float(ref_a4 * (2.0 ** ((midi_note - 69) / 12.0)))

    def _synthesize_sf2(
        self,
        spec: InstrumentSpec,
        midi_note: int,
        dur: float,
        midi_vel: int = 96,
    ) -> Optional[np.ndarray]:
        """透過 TinySoundFont 渲染無截斷雜音之真實立體聲 16-bit PCM 波形 (N, 2)，支援表情力度音色變化"""
        if not self.using_soundfont:
            return None

        play_key = spec.fixed_key if spec.fixed_key is not None else int(midi_note)
        if spec.fixed_key is None and spec.octave_shift_above is not None:
            while play_key > spec.octave_shift_above and play_key - 12 >= 24:
                play_key -= 12
        play_key = max(21, min(108, play_key))
        vel_clamped = max(36, min(124, int(midi_vel)))

        chan = 9 if spec.bank == 128 else 0
        hold_n = max(1024, int(self._sample_rate * dur))
        tail_n = max(2048, int(self._sample_rate * spec.tail_sec))

        with self._lock:
            try:
                # 徹底清空前次內部濾波器與殘響狀態，確保起音零殘留相位跳變
                self._tsf_synth.sounds_off(chan)
                self._tsf_synth.program_select(chan, self._sfid, spec.bank, spec.program)
                self._tsf_synth.noteon(chan, play_key, vel_clamped)
                hold_raw = self._tsf_synth.generate(hold_n)
                self._tsf_synth.noteoff(chan, play_key)
                tail_raw = self._tsf_synth.generate(tail_n)
                self._tsf_synth.sounds_off(chan)
            except Exception:
                return None

        hold_arr = np.frombuffer(hold_raw, dtype=np.float32).reshape(-1, 2)
        tail_arr = np.frombuffer(tail_raw, dtype=np.float32).reshape(-1, 2)
        stereo = np.concatenate((hold_arr, tail_arr), axis=0).copy()

        # 消除極微弱直流偏移（DC offset），避免切換音符時喇叭振膜跳動產生咔噠聲
        stereo -= np.mean(stereo, axis=0, keepdims=True)

        # 起音前 3ms 餘弦平滑淡入（斜率由 0 起步，徹底消除取樣起點非零爆音）
        fade_in_n = min(stereo.shape[0] // 4, max(16, int(self._sample_rate * 0.003)))
        if fade_in_n > 1:
            t_in = np.linspace(0.0, np.pi, fade_in_n, dtype=np.float32)
            env_in = 0.5 * (1.0 - np.cos(t_in))
            stereo[:fade_in_n] *= env_in[:, None]

        # 尾端長餘弦平滑收尾（120~250ms raised-cosine 漸弱至 0，絕不生硬切斷樂器共鳴！）
        fade_out_n = min(stereo.shape[0] // 2, max(64, int(self._sample_rate * spec.fade_out_sec)))
        if fade_out_n > 1:
            t_out = np.linspace(0.0, np.pi, fade_out_n, dtype=np.float32)
            env_out = 0.5 * (1.0 + np.cos(t_out))
            stereo[-fade_out_n:] *= env_out[:, None]

        # 套用固定樂器校準增益 + 柔性雙曲正切軟限幅（保留多音疊加動態餘裕，杜絕 SDL_mixer 破音！）
        stereo *= spec.gain
        stereo = 0.62 * np.tanh(stereo / 0.62)

        return (stereo * 32767.0).astype(np.int16)

    def _synthesize_numpy_fallback(self, t_key: str, midi_note: int, dur: float) -> np.ndarray:
        """無 SoundFont 時之純 NumPy 備援合成（回傳單聲道 16-bit PCM）"""
        n_samples = int(self._sample_rate * dur)
        t = np.linspace(0.0, dur, n_samples, endpoint=False, dtype=np.float32)
        freq = self.midi_to_freq(midi_note)

        if t_key in ("triangle", "snare", "bass_drum"):
            rng = np.random.default_rng(42)
            noise = rng.standard_normal(n_samples).astype(np.float32)
            if t_key == "triangle":
                wave = (np.sin(2 * np.pi * 2600 * t) + 0.6 * np.sin(2 * np.pi * 4120 * t)) * np.exp(-6.0 * t)
            elif t_key == "snare":
                wave = (0.65 * noise + 0.35 * np.sin(2 * np.pi * 185 * t)) * np.exp(-14.0 * t)
            else:
                wave = np.sin(2 * np.pi * (85.0 * np.exp(-6.0 * t) + 42.0) * t) * np.exp(-8.0 * t)
        elif t_key in ("sax", "clarinet", "oboe", "bassoon", "trumpet", "french_horn"):
            vibrato = 1.0 + 0.003 * np.sin(2.0 * np.pi * 5.2 * t)
            phase = 2.0 * np.pi * freq * np.cumsum(vibrato) / self._sample_rate
            wave = (
                1.00 * np.sin(phase)
                + 0.60 * np.sin(2.0 * phase)
                + 0.38 * np.sin(3.0 * phase)
                + 0.20 * np.sin(4.0 * phase)
            )
            a_n = max(1, int(min(0.035, dur * 0.20) * self._sample_rate))
            r_n = max(1, int(min(0.06, dur * 0.25) * self._sample_rate))
            wave[:a_n] *= np.linspace(0.0, 1.0, a_n, dtype=np.float32)
            wave[-r_n:] *= np.linspace(1.0, 0.0, r_n, dtype=np.float32)
        elif t_key in ("flute", "organ"):
            phase = 2.0 * np.pi * freq * t
            wave = 1.00 * np.sin(phase) + 0.28 * np.sin(2.0 * phase) + 0.10 * np.sin(3.0 * phase)
            a_n = max(1, int(min(0.04, dur * 0.22) * self._sample_rate))
            r_n = max(1, int(min(0.07, dur * 0.25) * self._sample_rate))
            wave[:a_n] *= np.linspace(0.0, 1.0, a_n, dtype=np.float32)
            wave[-r_n:] *= np.linspace(1.0, 0.0, r_n, dtype=np.float32)
        else:
            phase = 2.0 * np.pi * freq * t
            wave = (
                1.00 * np.sin(phase) * np.exp(-2.2 * t)
                + 0.45 * np.sin(2.0 * phase) * np.exp(-3.5 * t)
                + 0.22 * np.sin(3.0 * phase) * np.exp(-5.0 * t)
                + 0.10 * np.sin(4.0 * phase) * np.exp(-6.5 * t)
            )
            a_n = max(1, int(0.008 * self._sample_rate))
            r_n = max(1, int(min(0.04, dur * 0.2) * self._sample_rate))
            wave[:a_n] *= np.linspace(0.0, 1.0, a_n, dtype=np.float32)
            wave[-r_n:] *= np.linspace(1.0, 0.0, r_n, dtype=np.float32)

        peak = float(np.max(np.abs(wave)))
        if peak > 1e-6:
            wave = wave / peak * 0.50
        return (wave * 32767.0).astype(np.int16)

    @staticmethod
    def _apply_tone_color(pcm: np.ndarray, muted: bool = False, harmonic: bool = False) -> np.ndarray:
        """對 16-bit PCM 波形套用弱音器（con sord. 絲絨柔化高頻泛音）或泛音（Harmonic 清透高泛音）音色濾波。"""
        if not muted and not harmonic:
            return pcm
        arr = pcm.astype(np.float32)
        if muted:
            # 3 點加權滑動低通濾波 (2 次疊代)，柔化弦樂/銅管高頻毛邊，呈現真實弱音器溫暖音色且零相位爆音
            for _ in range(2):
                if arr.ndim == 2:
                    mid = 0.25 * arr[:-2] + 0.50 * arr[1:-1] + 0.25 * arr[2:]
                    arr = np.vstack((arr[:1], mid, arr[-1:]))
                else:
                    mid = 0.25 * arr[:-2] + 0.50 * arr[1:-1] + 0.25 * arr[2:]
                    arr = np.concatenate((arr[:1], mid, arr[-1:]))
            arr *= 0.88
        if harmonic:
            # 一階高通突顯清亮笛音泛音質感
            if arr.ndim == 2:
                hp = arr[1:] - 0.72 * arr[:-1]
                arr = np.vstack((arr[:1] * 0.28, hp)) * 1.15
            else:
                hp = arr[1:] - 0.72 * arr[:-1]
                arr = np.concatenate((arr[:1] * 0.28, hp)) * 1.15
        return np.clip(arr, -32767.0, 32767.0).astype(np.int16)

    def _play_cached_pcm(self, cache_key: tuple, build_fn, volume_scale: float, base_factor: float = 0.84):
        if not self._enabled or _audio_backend != "pygame":
            return
        snd = self._cache.get(cache_key)
        if snd is None:
            pcm = build_fn()
            if pcm is None or len(pcm) == 0:
                return
            try:
                init_info = pygame.mixer.get_init()
                mixer_channels = init_info[2] if init_info else 2
                if mixer_channels == 2 and pcm.ndim == 1:
                    pcm = np.column_stack((pcm, pcm))
                elif mixer_channels == 1 and pcm.ndim == 2:
                    pcm = np.mean(pcm.astype(np.float32), axis=1).astype(np.int16)
                snd = pygame.sndarray.make_sound(np.ascontiguousarray(pcm))
                if len(self._cache) > 640:
                    self._cache.clear()
                self._cache[cache_key] = snd
            except Exception:
                return
        try:
            eff_vol = max(0.04, min(1.0, (self._volume * base_factor) * float(volume_scale)))
            snd.set_volume(eff_vol)
            ch = pygame.mixer.find_channel(True)
            if ch is not None:
                ch.play(snd)
                self._active_channel = ch
            else:
                self._active_channel = snd.play()
        except Exception:
            pass

    def synthesize_wave(
        self,
        midi_note: int,
        duration_sec: float,
        timbre: Optional[str] = None,
        midi_vel: int = 96,
        muted: bool = False,
        harmonic: bool = False,
    ) -> np.ndarray:
        """合成指定音高、時長、音色與力度之 16-bit PCM 波形陣列（SF2 模式回傳立體聲 (N, 2)）"""
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY["piano"])
        dur = max(0.05, min(5.5, float(duration_sec)))

        sf2_wave = self._synthesize_sf2(spec, midi_note, dur, midi_vel=midi_vel)
        raw = sf2_wave if sf2_wave is not None else self._synthesize_numpy_fallback(spec.key, midi_note, dur)
        return self._apply_tone_color(raw, muted=muted, harmonic=harmonic)

    def play_note(
        self,
        midi_note: int,
        duration_sec: float = 0.35,
        volume_scale: float = 1.0,
        timbre: Optional[str] = None,
        expression_vel: Optional[float] = None,
        muted: bool = False,
        harmonic: bool = False,
    ):
        """即時無縫播放指定 MIDI 音符（支援強弱力度 pp..ff 音色層次、弱音器、泛音與漸強漸弱連續音量）"""
        if not self._enabled or _audio_backend != "pygame":
            return
        if midi_note < 21 or midi_note > 108:
            return

        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        # 依表情力度 (pp / mf / ff) 分為 3 檔真實打弦/運弓力度音色：柔美 (70)、自然 (96)、明亮強奏 (118)
        exp_v = float(volume_scale if expression_vel is None else expression_vel)
        midi_vel = 70 if exp_v <= 0.64 else (118 if exp_v >= 1.06 else 96)
        dur_bucket = max(50, min(5200, int(round(duration_sec * 1000 / 25) * 25)))
        cache_key = (spec.key, int(midi_note), dur_bucket, midi_vel, bool(muted), bool(harmonic))
        self._play_cached_pcm(
            cache_key,
            lambda: self.synthesize_wave(
                midi_note, dur_bucket / 1000.0, spec.key,
                midi_vel=midi_vel, muted=muted, harmonic=harmonic,
            ),
            volume_scale=volume_scale,
        )

    def play_chord(
        self,
        midi_notes: List[int],
        duration_sec: float = 0.35,
        volume_scale: float = 1.0,
        timbre: Optional[str] = None,
        muted: bool = False,
        harmonic: bool = False,
    ):
        """同時播放多顆和弦或鋼琴雙手／重奏總譜音符，保留表情力度音色並防止多音疊加破音"""
        valid = sorted({int(m) for m in midi_notes if 21 <= int(m) <= 108})
        if not valid:
            return
        scale = float(volume_scale) / (len(valid) ** 0.32)
        for m in valid:
            self.play_note(
                m,
                duration_sec=duration_sec,
                volume_scale=scale,
                timbre=timbre,
                expression_vel=float(volume_scale),
                muted=muted,
                harmonic=harmonic,
            )

    def synthesize_trill_wave(
        self,
        midi_note: int,
        upper_midi: int,
        duration_sec: float = 0.5,
        timbre: Optional[str] = None,
        midi_vel: int = 96,
    ) -> np.ndarray:
        """合成敏捷清脆的顫音 (tr~~~~~) 波形：
        - 弦樂（小提琴／中提琴／大提琴）：以 ~22.7 Hz (~44ms/音 ≈ 11.4 週/秒) 高速手指交替，且第 2 音起直接擷取運弓穩態共鳴區段，消除慢速起弓延遲；
        - 管樂：~20.8 Hz (~48ms/音)；鋼琴／撥弦：~17.2 Hz (~58ms/音)。
        """
        dur = max(0.12, min(5.5, float(duration_sec)))
        sr = self._sample_rate
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        is_bowed = spec.key in ("violin", "viola", "cello", "contrabass")
        is_sustained = spec.key not in ("piano", "pizzicato", "pizz", "guitar", "harp", "marimba", "timpani", "triangle", "snare", "bass_drum")
        step_sec = 0.044 if is_bowed else (0.048 if is_sustained else 0.058)
        n_steps = max(2, int(round(dur / step_sec)))
        actual_step = dur / n_steps
        step_samples = max(256, int(round(actual_step * sr)))
        fade_samples = min(step_samples // 3, int(round((0.007 if is_sustained else 0.010) * sr)))
        sustain_off = int(round(0.055 * sr)) if is_sustained else 0

        render_dur = max(0.28, actual_step + 0.14) if is_sustained else (actual_step + 0.04)
        w_main = self.synthesize_wave(midi_note, render_dur, spec.key, midi_vel=midi_vel)
        w_up = self.synthesize_wave(upper_midi, render_dur, spec.key, midi_vel=midi_vel)
        if w_main.ndim == 1:
            w_main = np.column_stack((w_main, w_main))
        if w_up.ndim == 1:
            w_up = np.column_stack((w_up, w_up))

        seg_len = step_samples + fade_samples

        def _slice_seg(w_arr: np.ndarray, offset: int, fade_in: bool) -> np.ndarray:
            arr = w_arr.astype(np.float32)
            off = min(offset, max(0, len(arr) - seg_len))
            chunk = arr[off:off + seg_len]
            if len(chunk) >= seg_len:
                out = chunk.copy()
            else:
                out = np.zeros((seg_len, 2), dtype=np.float32)
                out[:len(chunk)] = chunk
            if fade_samples > 2:
                t_f = np.linspace(0.0, np.pi * 0.5, fade_samples, dtype=np.float32)[:, None]
                if fade_in:
                    out[:fade_samples] *= np.sin(t_f)
                out[-fade_samples:] *= np.cos(t_f)
            return out

        seg_main_atk = _slice_seg(w_main, offset=0, fade_in=False)
        seg_main_sus = _slice_seg(w_main, offset=sustain_off, fade_in=True)
        seg_up_sus = _slice_seg(w_up, offset=sustain_off, fade_in=True)

        total_len = n_steps * step_samples + fade_samples
        mix = np.zeros((total_len, 2), dtype=np.float32)
        for k in range(n_steps):
            s0 = k * step_samples
            seg = seg_main_atk if k == 0 else (seg_main_sus if (k % 2 == 0) else seg_up_sus)
            mix[s0:s0 + seg_len] += seg

        # 結尾柔和收尾避免爆音
        tail = min(len(mix) // 4, int(round(0.030 * sr)))
        if tail > 4:
            mix[-tail:] *= np.linspace(1.0, 0.0, tail, dtype=np.float32)[:, None]
        return np.clip(mix, -32767.0, 32767.0).astype(np.int16)

    def play_trill(
        self,
        midi_note: int,
        upper_midi: int,
        duration_sec: float = 0.5,
        volume_scale: float = 1.0,
        timbre: Optional[str] = None,
        muted: bool = False,
    ):
        """播放顫音 (tr~~~~~)：快速流暢交替主音與上方鄰音"""
        if not self._enabled or _audio_backend != "pygame":
            return
        if midi_note < 21 or midi_note > 108:
            return
        up_m = max(21, min(108, int(upper_midi)))
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        exp_v = float(volume_scale)
        midi_vel = 70 if exp_v <= 0.64 else (118 if exp_v >= 1.06 else 96)
        dur_bucket = max(120, min(5200, int(round(duration_sec * 1000 / 50) * 50)))
        cache_key = ("trill", spec.key, int(midi_note), up_m, dur_bucket, midi_vel, bool(muted))
        self._play_cached_pcm(
            cache_key,
            lambda: self._apply_tone_color(
                self.synthesize_trill_wave(midi_note, up_m, dur_bucket / 1000.0, spec.key, midi_vel=midi_vel),
                muted=muted,
            ),
            volume_scale=volume_scale,
        )

    def synthesize_ornament_wave(
        self,
        midi_note: int,
        upper_midi: int,
        lower_midi: int,
        kind: str = "mordent",
        duration_sec: float = 0.45,
        timbre: Optional[str] = None,
        midi_vel: int = 96,
    ) -> np.ndarray:
        """合成波音／短顫音 (mordent / lower_mordent) 與迴音 (turn / inverted_turn) 之敏捷交叉淡化立體聲波形。"""
        dur = max(0.16, min(5.5, float(duration_sec)))
        sr = self._sample_rate
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        is_sustained = spec.key not in ("piano", "pizzicato", "pizz", "guitar", "harp", "marimba", "timpani", "triangle", "snare", "bass_drum")
        main_m = max(21, min(108, int(midi_note)))
        up_m = max(21, min(108, int(upper_midi)))
        lo_m = max(21, min(108, int(lower_midi)))

        if kind in ("mordent", "lower_mordent"):
            aux_m = lo_m if kind == "lower_mordent" else up_m
            orn_step = min(0.040 if is_sustained else 0.052, dur * 0.20)
            rem_dur = max(0.06, dur - 2.0 * orn_step)
            seq = [(main_m, orn_step), (aux_m, orn_step), (main_m, rem_dur)]
        elif kind == "inverted_turn":
            orn_step = min(0.048 if is_sustained else 0.060, dur * 0.19)
            rem_dur = max(0.06, dur - 3.0 * orn_step)
            seq = [(lo_m, orn_step), (main_m, orn_step), (up_m, orn_step), (main_m, rem_dur)]
        else:
            # 標準迴音 (turn): 上鄰音 -> 主音 -> 下鄰音 -> 主音
            orn_step = min(0.048 if is_sustained else 0.060, dur * 0.19)
            rem_dur = max(0.06, dur - 3.0 * orn_step)
            seq = [(up_m, orn_step), (main_m, orn_step), (lo_m, orn_step), (main_m, rem_dur)]

        xfade = max(32, int(round((0.007 if is_sustained else 0.010) * sr)))
        sustain_off = int(round(0.055 * sr)) if is_sustained else 0
        segs = []
        total_samples = xfade
        for idx_s, (p_m, s_dur) in enumerate(seq):
            s_n = max(256, int(round(s_dur * sr)))
            render_d = max(0.24, s_dur + 0.12) if (is_sustained and idx_s > 0) else (s_dur + 0.03)
            w = self.synthesize_wave(p_m, render_d, spec.key, midi_vel=midi_vel)
            if w.ndim == 1:
                w = np.column_stack((w, w))
            wf = w.astype(np.float32)
            need_n = s_n + xfade
            off_s = min(sustain_off, max(0, len(wf) - need_n)) if (is_sustained and idx_s > 0) else 0
            chunk = wf[off_s:off_s + need_n]
            if len(chunk) >= need_n:
                seg = chunk.copy()
            else:
                seg = np.zeros((need_n, 2), dtype=np.float32)
                seg[:len(chunk)] = chunk
            if xfade > 2 and len(seg) > xfade * 2:
                tf = np.linspace(0.0, np.pi * 0.5, xfade, dtype=np.float32)[:, None]
                if idx_s > 0:
                    seg[:xfade] *= np.sin(tf)
                seg[-xfade:] *= np.cos(tf)
            segs.append((seg, s_n))
            total_samples += s_n

        mix = np.zeros((total_samples, 2), dtype=np.float32)
        pos = 0
        for seg, s_n in segs:
            mix[pos:pos + len(seg)] += seg
            pos += s_n
        tail = min(len(mix) // 4, int(round(0.035 * sr)))
        if tail > 4:
            mix[-tail:] *= np.linspace(1.0, 0.0, tail, dtype=np.float32)[:, None]
        return np.clip(mix, -32767.0, 32767.0).astype(np.int16)

    def play_ornament(
        self,
        midi_note: int,
        upper_midi: int,
        lower_midi: int,
        kind: str = "mordent",
        duration_sec: float = 0.45,
        volume_scale: float = 1.0,
        timbre: Optional[str] = None,
        muted: bool = False,
    ):
        """播放波音 (mordent / lower_mordent) 或迴音 (turn / inverted_turn)"""
        if not self._enabled or _audio_backend != "pygame" or not (21 <= midi_note <= 108):
            return
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        midi_vel = 70 if volume_scale <= 0.64 else (118 if volume_scale >= 1.06 else 96)
        dur_bucket = max(160, min(5200, int(round(duration_sec * 1000 / 50) * 50)))
        cache_key = ("orn", kind, spec.key, int(midi_note), int(upper_midi), int(lower_midi), dur_bucket, midi_vel, bool(muted))
        self._play_cached_pcm(
            cache_key,
            lambda: self._apply_tone_color(
                self.synthesize_ornament_wave(
                    midi_note, upper_midi, lower_midi, kind=kind,
                    duration_sec=dur_bucket / 1000.0, timbre=spec.key, midi_vel=midi_vel,
                ),
                muted=muted,
            ),
            volume_scale=volume_scale,
        )

    def synthesize_arpeggio_wave(
        self,
        midi_notes: List[int],
        duration_sec: float = 0.6,
        timbre: Optional[str] = None,
        midi_vel: int = 96,
        downward: bool = False,
    ) -> np.ndarray:
        """合成琶音記號 (Arpeggio 𝆃) 滾奏波形：各音以 ~32ms 依序錯開起音並完整延音疊合。"""
        valid = sorted({int(m) for m in midi_notes if 21 <= int(m) <= 108}, reverse=bool(downward))
        if not valid:
            return np.zeros((1024, 2), dtype=np.int16)
        dur = max(0.16, min(5.5, float(duration_sec)))
        sr = self._sample_rate
        n_notes = len(valid)
        stagger_sec = min(0.036, (dur * 0.42) / max(1, n_notes))
        stagger_n = max(128, int(round(stagger_sec * sr)))

        waves = []
        max_end = 0
        for idx, mv in enumerate(valid):
            off_n = idx * stagger_n
            rem_d = max(0.10, dur - idx * stagger_sec)
            w = self.synthesize_wave(mv, rem_d, timbre, midi_vel=midi_vel)
            if w.ndim == 1:
                w = np.column_stack((w, w))
            waves.append((off_n, w.astype(np.float32)))
            max_end = max(max_end, off_n + len(w))

        mix = np.zeros((max_end, 2), dtype=np.float32)
        norm = max(1.0, (n_notes ** 0.48))
        for off_n, wf in waves:
            mix[off_n:off_n + len(wf)] += wf / norm
        peak = float(np.max(np.abs(mix))) if len(mix) else 1.0
        if peak > 29000.0:
            mix *= (29000.0 / peak)
        return np.clip(mix, -32767.0, 32767.0).astype(np.int16)

    def play_arpeggio(
        self,
        midi_notes: List[int],
        duration_sec: float = 0.6,
        volume_scale: float = 1.0,
        timbre: Optional[str] = None,
        downward: bool = False,
        muted: bool = False,
    ):
        """播放琶音 (Arpeggio 𝆃) 滾奏和弦"""
        valid = tuple(sorted({int(m) for m in midi_notes if 21 <= int(m) <= 108}))
        if not valid:
            return
        if len(valid) == 1:
            self.play_note(valid[0], duration_sec=duration_sec, volume_scale=volume_scale, timbre=timbre, muted=muted)
            return
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        midi_vel = 70 if volume_scale <= 0.64 else (118 if volume_scale >= 1.06 else 96)
        dur_bucket = max(160, min(5200, int(round(duration_sec * 1000 / 50) * 50)))
        cache_key = ("arp", spec.key, valid, dur_bucket, midi_vel, bool(downward), bool(muted))
        self._play_cached_pcm(
            cache_key,
            lambda: self._apply_tone_color(
                self.synthesize_arpeggio_wave(
                    list(valid), dur_bucket / 1000.0, spec.key,
                    midi_vel=midi_vel, downward=downward,
                ),
                muted=muted,
            ),
            volume_scale=volume_scale,
        )

    def synthesize_glissando_wave(
        self,
        start_midi: int,
        end_midi: int,
        duration_sec: float = 0.5,
        timbre: Optional[str] = None,
        midi_vel: int = 96,
    ) -> np.ndarray:
        """合成滑音 (Glissando / Portamento) 波形：於起音與目標音之間快速流暢滑過半音階。"""
        m0 = max(21, min(108, int(start_midi)))
        m1 = max(21, min(108, int(end_midi)))
        dur = max(0.14, min(4.5, float(duration_sec)))
        if m0 == m1:
            w = self.synthesize_wave(m0, dur, timbre, midi_vel=midi_vel)
            return np.column_stack((w, w)) if w.ndim == 1 else w
        step_dir = 1 if m1 > m0 else -1
        span = abs(m1 - m0)
        # 若跨度超過 14 半音，以全音步進讓滑奏輕快清晰；否則逐半音滑奏
        stride = 2 if span > 14 else 1
        pitches = list(range(m0, m1, step_dir * stride))
        if not pitches:
            pitches = [m0]
        sr = self._sample_rate
        # 起音佔前 35% 時長、後 65% 快速滑向目標音（符合真實小提琴/鋼琴滑奏詮釋）
        hold0 = dur * 0.35
        glide_dur = max(0.08, dur - hold0)
        per_step = glide_dur / max(1, len(pitches))
        xfade = max(24, int(round(0.008 * sr)))

        segs = []
        total_n = xfade
        for idx, pm in enumerate(pitches):
            sd = (hold0 + per_step) if idx == 0 else per_step
            sn = max(180, int(round(sd * sr)))
            vel_i = midi_vel if idx == 0 else max(48, int(midi_vel * 0.82))
            w = self.synthesize_wave(pm, max(0.05, sd + 0.02), timbre, midi_vel=vel_i)
            if w.ndim == 1:
                w = np.column_stack((w, w))
            wf = w.astype(np.float32)
            need = sn + xfade
            seg = wf[:need].copy() if len(wf) >= need else np.pad(wf, ((0, need - len(wf)), (0, 0)))
            if xfade > 2 and len(seg) > xfade * 2:
                tf = np.linspace(0.0, np.pi * 0.5, xfade, dtype=np.float32)[:, None]
                seg[:xfade] *= np.sin(tf)
                seg[-xfade:] *= np.cos(tf)
            segs.append((seg, sn))
            total_n += sn

        mix = np.zeros((total_n, 2), dtype=np.float32)
        pos = 0
        for seg, sn in segs:
            mix[pos:pos + len(seg)] += seg
            pos += sn
        tail = min(len(mix) // 4, int(round(0.025 * sr)))
        if tail > 4:
            mix[-tail:] *= np.linspace(1.0, 0.0, tail, dtype=np.float32)[:, None]
        return np.clip(mix, -32767.0, 32767.0).astype(np.int16)

    def play_glissando(
        self,
        start_midi: int,
        end_midi: int,
        duration_sec: float = 0.5,
        volume_scale: float = 1.0,
        timbre: Optional[str] = None,
        muted: bool = False,
    ):
        """播放滑音 (Glissando / Portamento)"""
        if not self._enabled or _audio_backend != "pygame" or not (21 <= start_midi <= 108):
            return
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        midi_vel = 70 if volume_scale <= 0.64 else (118 if volume_scale >= 1.06 else 96)
        dur_bucket = max(140, min(4500, int(round(duration_sec * 1000 / 50) * 50)))
        cache_key = ("gliss", spec.key, int(start_midi), int(end_midi), dur_bucket, midi_vel, bool(muted))
        self._play_cached_pcm(
            cache_key,
            lambda: self._apply_tone_color(
                self.synthesize_glissando_wave(
                    start_midi, end_midi, dur_bucket / 1000.0, spec.key, midi_vel=midi_vel,
                ),
                muted=muted,
            ),
            volume_scale=volume_scale,
        )

    def synthesize_tremolo_wave(
        self,
        chord_a: List[int],
        chord_b: List[int],
        duration_sec: float = 1.0,
        timbre: Optional[str] = None,
        midi_vel: int = 96,
    ) -> np.ndarray:
        """合成自然流暢的單／雙和弦震音 (Tremolo) 波形：
        - 雙和弦震音 (chord_a != chord_b)：以 ~10.5 Hz (~95ms/次) 均勻重疊交替，具真實鋼琴延音踏板共鳴感；
        - 單音／單和弦擦弦震音 (chord_a == chord_b)：以 ~11.8 Hz (~85ms/次) 快速擦弦重覆，顆粒分明不混濁。
        """
        dur = max(0.16, min(6.5, float(duration_sec)))
        sr = self._sample_rate
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        ca_u = sorted(set(chord_a))
        cb_u = sorted(set(chord_b))
        is_single = (ca_u == cb_u)
        # 若為擦弦／管樂之單音二度／小三度隱藏實奏交替（如小提琴 Eb5 ↔ F#5 增二度顫音），直接採用高速連弓手指顫音合成！
        if (
            (not is_single)
            and spec.key not in ("piano", "pizzicato", "pizz", "guitar", "harp", "marimba", "timpani", "triangle", "snare", "bass_drum")
            and len(ca_u) == 1
            and len(cb_u) == 1
            and 1 <= abs(ca_u[0] - cb_u[0]) <= 4
        ):
            return self.synthesize_trill_wave(ca_u[0], cb_u[0], duration_sec=dur, timbre=spec.key, midi_vel=midi_vel)
        step_sec = 0.072 if is_single else 0.095
        n_steps = max(2, int(round(dur / step_sec)))
        actual_step = dur / n_steps
        step_samples = max(256, int(round(actual_step * sr)))

        def _synth_chord_strike(notes: List[int]) -> np.ndarray:
            valid = [max(21, min(108, int(n))) for n in notes if 21 <= int(n) <= 108]
            if not valid:
                return np.zeros((step_samples, 2), dtype=np.float32)
            strike_dur = (actual_step * 1.35) if is_single else min(0.26, actual_step * 2.8)
            acc = None
            for mv in valid:
                w = self.synthesize_wave(mv, strike_dur, timbre, midi_vel=midi_vel)
                if w.ndim == 1:
                    w = np.column_stack((w, w))
                wf = w.astype(np.float32)
                if acc is None:
                    acc = wf
                else:
                    L = max(len(acc), len(wf))
                    if len(acc) < L:
                        acc = np.pad(acc, ((0, L - len(acc)), (0, 0)))
                    if len(wf) < L:
                        wf = np.pad(wf, ((0, L - len(wf)), (0, 0)))
                    acc += wf
            # 依和弦音數平滑正規化，避免震音低音過載破音
            norm = (len(valid) ** 0.58) * (1.20 if is_single else 1.45)
            acc /= max(1.0, norm)
            atk = min(len(acc) // 5, int(round((0.010 if is_single else 0.006) * sr)))
            if atk > 2:
                acc[:atk] *= np.linspace(0.0, 1.0, atk, dtype=np.float32)[:, None]
            rel = min(len(acc) // 2, int(round((0.025 if is_single else 0.045) * sr)))
            if rel > 2:
                acc[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)[:, None]
            return acc

        seg_a = _synth_chord_strike(chord_a)
        seg_b = seg_a if is_single else _synth_chord_strike(chord_b)
        seg_max = max(len(seg_a), len(seg_b))
        total_len = n_steps * step_samples + seg_max
        mix = np.zeros((total_len, 2), dtype=np.float32)
        for k in range(n_steps):
            s0 = k * step_samples
            seg = seg_a if (k % 2 == 0) else seg_b
            mix[s0:s0 + len(seg)] += seg

        # 截切至目標時長加上柔和自然尾韻
        keep_len = min(total_len, int(round((dur + 0.08) * sr)))
        mix = mix[:keep_len]
        tail = min(len(mix) // 4, int(round(0.045 * sr)))
        if tail > 4:
            mix[-tail:] *= np.linspace(1.0, 0.0, tail, dtype=np.float32)[:, None]
        peak = float(np.max(np.abs(mix))) if len(mix) else 1.0
        if peak > 28000.0:
            mix *= (28000.0 / peak)
        return np.clip(mix, -32767.0, 32767.0).astype(np.int16)

    def play_tremolo(
        self,
        chord_a: List[int],
        chord_b: List[int],
        duration_sec: float = 1.0,
        volume_scale: float = 1.0,
        timbre: Optional[str] = None,
        muted: bool = False,
    ):
        """播放快速單／雙和弦震音 (Tremolo)"""
        if not self._enabled or _audio_backend != "pygame":
            return
        ca = tuple(sorted(set(int(m) for m in chord_a if 21 <= int(m) <= 108)))
        cb = tuple(sorted(set(int(m) for m in chord_b if 21 <= int(m) <= 108)))
        if not ca or not cb:
            return
        t_key = self.TIMBRES.get(timbre, timbre) if timbre else self._timbre
        spec = self._SPECS_BY_KEY.get(t_key, self._SPECS_BY_KEY.get(self._timbre, self._SPECS_BY_KEY["piano"]))
        exp_v = float(volume_scale)
        midi_vel = 70 if exp_v <= 0.64 else (118 if exp_v >= 1.06 else 96)
        dur_bucket = max(160, min(6500, int(round(duration_sec * 1000 / 60) * 60)))
        cache_key = ("tremolo", spec.key, ca, cb, dur_bucket, midi_vel, bool(muted))
        self._play_cached_pcm(
            cache_key,
            lambda: self._apply_tone_color(
                self.synthesize_tremolo_wave(list(ca), list(cb), dur_bucket / 1000.0, spec.key, midi_vel=midi_vel),
                muted=muted,
            ),
            volume_scale=volume_scale,
            base_factor=0.80,
        )

    def play_metronome_click(self, accent: bool = False):
        """播放清脆木魚節拍器聲響（不受樂譜靜音開關限制，供自動翻譜 2 小節預備拍與跟拍練習使用）"""
        if _audio_backend != "pygame":
            return
        cache_key = ("metro_click", bool(accent))
        snd = self._cache.get(cache_key)
        if snd is None:
            sr = self._sample_rate
            n = int(round(0.036 * sr))
            t = np.arange(n, dtype=np.float32) / float(sr)
            freq = 1380.0 if accent else 920.0
            env = np.exp(-t * 95.0)
            wave = (0.72 * np.sin(2.0 * np.pi * freq * t) + 0.28 * np.sin(2.0 * np.pi * freq * 2.1 * t)) * env
            if n > 40:
                wave[:32] *= np.linspace(0.0, 1.0, 32, dtype=np.float32)
            gain = 26000.0 if accent else 19000.0
            mono = np.clip(wave * gain, -32767.0, 32767.0).astype(np.int16)
            try:
                init_info = pygame.mixer.get_init()
                mixer_channels = init_info[2] if init_info else 2
                pcm = np.column_stack((mono, mono)) if mixer_channels == 2 else mono
                snd = pygame.sndarray.make_sound(np.ascontiguousarray(pcm))
                self._cache[cache_key] = snd
            except Exception:
                return
        try:
            snd.set_volume(min(1.0, max(0.2, self._volume * (0.95 if accent else 0.72))))
            ch = pygame.mixer.find_channel(True)
            if ch is not None:
                ch.play(snd)
            else:
                snd.play()
        except Exception:
            pass

    def stop_all(self):
        """平滑淡出停止目前播放中的樂音"""
        if _audio_backend == "pygame":
            try:
                pygame.mixer.fadeout(60)
                self._active_channel = None
            except Exception:
                pass
