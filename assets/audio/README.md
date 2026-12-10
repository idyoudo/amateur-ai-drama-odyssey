# AADO Commercial Audio Stem Bank

零版权物理建模母带音频素材库（由 `tools/build_audio_bank.py` 确定性生成），由 `film/audio/sound_engine.py` 自动加载。

- `bgm/`: `mystery_tension`, `confrontation_high`, `humiliation_cold`, `payoff_rise`, `warm_memory`
- `ambience/`: `outdoor_river`, `rain_night`, `urban_night`, `indoor_quiet`, `hall_crowd`
- `sfx/`: 12 类商业短剧 Foley 音效

支持零代码替换为自有商用授权 WAV（保持同名即可，或通过环境变量 `AADO_AUDIO_BANK_DIR` 指向外部曲库目录）。
