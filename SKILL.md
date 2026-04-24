---
name: mimo-video-dub
description: |
  MiMo V2.5 TTS 视频自动配音技能。通过 faster-whisper 本地 ASR 提取视频原文，
  MiMo V2.5 TTS 生成新配音，FFmpeg 合成输出视频。
  支持三种 TTS 模式：预置音色、音色设计、音色克隆。
  支持：原音替换、音色克隆、音色设计、自然语言风格控制、翻译配音、保留背景音。
  语音识别完全本地运行，无需 VPN。TTS 使用小米 MiMo API，无需本地部署。
  触发条件：用户需要给视频配音、视频翻译、视频语音替换、视频配音生成。
  要求：Python >= 3.8，系统安装 FFmpeg，MIMO_API_KEY 环境变量，依赖 openai + faster-whisper + modelscope。
---

# MiMo V2.5 TTS Video Dub — AI Agent 自动给视频配音

通过 faster-whisper 本地 ASR 提取视频中的语音文本，MiMo V2.5 TTS 生成新配音，FFmpeg 合成输出视频。**无需 VPN，无需本地 TTS 服务，语音识别完全本地运行，TTS 使用小米 MiMo 云端 API。**

## 快速开始

```bash
# 预置音色配音（默认音色 冰糖）
python video_dub.py input.mp4 -o output.mp4

# 指定预置音色
python video_dub.py input.mp4 --voice "茉莉" -o output.mp4

# 克隆参考音色
python video_dub.py input.mp4 --ref-audio speaker.wav -o output.mp4

# 音色设计（文本描述生成音色）
python video_dub.py input.mp4 --tts-mode voicedesign --context "中年男性，沉稳有力" -o output.mp4

# 自然语言风格控制
python video_dub.py input.mp4 --voice "冰糖" --context "用温柔的语气，语速稍慢" -o output.mp4

# 无音频视频，使用字幕文件配音
python video_dub.py input.mp4 --subtitle subtitles.srt -o output.mp4

# 翻译配音（中文→英文，翻译功能需要腾讯云SecretId/SecretKey）
python video_dub.py input.mp4 --target-lang en -o output.mp4

# 保留原始背景音
python video_dub.py input.mp4 --keep-bg -o output.mp4

# 使用轻量 ASR 模型（低内存）
python video_dub.py input.mp4 --asr-model base -o output.mp4

# 使用 GPU 加速 ASR
python video_dub.py input.mp4 --asr-device cuda --asr-compute-type float16 -o output.mp4
```

## 命令参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `video` | 输入视频文件路径（必需） | - |
| `-o, --output` | 输出视频文件路径 | `output_dubbed.mp4` |
| `--target-lang` | 目标语言代码（如 en, ja, ko），指定后启用翻译 | 无 |
| `--source-lang` | 源语言代码，不指定则自动检测 | 无 |
| `--voice` | 预置音色名称 | `冰糖` |
| `--ref-audio` | 参考音频文件路径（自动切换到 voiceclone 模式） | 无 |
| `--context` | 自然语言风格控制指令 / 音色描述（导演模式） | 无 |
| `--tts-mode` | TTS 模式: auto/preset/voicedesign/voiceclone | `auto` |
| `--subtitle` | 字幕文件路径 (.srt/.ass)，跳过 ASR | 无 |
| `--mimo-api-key` | MiMo API 密钥 | `MIMO_API_KEY` 环境变量 |
| `--mimo-api-base` | MiMo API 地址 | `https://api.xiaomimimo.com/v1` |
| `--asr-model` | faster-whisper 模型大小 | `large-v3` |
| `--asr-device` | ASR 推理设备 cpu/cuda | `cpu` |
| `--asr-compute-type` | ASR 计算精度 int8/float16/float32 | `int8` |
| `--translate-model` | 翻译模型 | `hunyuan-translation-lite` |
| `--translate-secret-id` | 腾讯云 SecretId | `TENCENTCLOUD_SECRET_ID` 环境变量 |
| `--translate-secret-key` | 腾讯云 SecretKey | `TENCENTCLOUD_SECRET_KEY` 环境变量 |
| `--keep-bg` | 保留原始背景音 | 关闭 |
| `--bg-volume` | 背景音量比例 0.0-1.0 | `0.2` |
| `--concurrency` | TTS 并发请求数 | `5` |

## 三种 TTS 模式

### 1. 预置音色模式（默认）

```bash
python video_dub.py input.mp4 --voice "冰糖" -o output.mp4
```

- 使用 MiMo V2.5 内置精品音色，8 种音色可选
- 支持 `--context` 自然语言风格控制
- 支持音频标签控制（括号内描述语气情绪）
- 支持唱歌

**可用预置音色：**

| 音色名 | Voice ID | 语言 | 性别 | 风格 |
|--------|----------|------|------|------|
| 冰糖 | `冰糖` | 中文 | 女性 | 活泼少女 |
| 茉莉 | `茉莉` | 中文 | 女性 | 知性女声 |
| 苏打 | `苏打` | 中文 | 男性 | 阳光少年 |
| 白桦 | `白桦` | 中文 | 男性 | 成熟男声 |
| Mia | `Mia` | English | Female | Lively girl |
| Chloe | `Chloe` | English | Female | Sweet Dreamy |
| Milo | `Milo` | English | Male | Sunny boy |
| Dean | `Dean` | English | Male | Steady Gentle |

### 2. 音色设计模式

```bash
python video_dub.py input.mp4 --tts-mode voicedesign --context "中年男性，沉稳有力" -o output.mp4
```

- 通过文本描述自动生成独特音色
- `--context` 参数同时控制音色和风格
- 适合需要独特音色的场景

### 3. 音色克隆模式

```bash
python video_dub.py input.mp4 --ref-audio speaker.wav -o output.mp4
```

- 使用音频样本精准复刻音色
- 支持 `--context` 添加导演模式指令
- 参考 audio 仅支持 mp3/wav，最大 10 MB

> **工作流技巧：** 可以先用 voicedesign 模式生成满意音色的音频，再将该音频作为 voiceclone 的参考样本，实现「设计 → 克隆」工作流。

## 自然语言风格控制

所有模式都支持 `--context` 参数进行自然语言控制：

```bash
# 温柔语气
python video_dub.py input.mp4 --voice "冰糖" --context "用温柔的语气，语速稍慢" -o output.mp4

# 导演模式（角色+场景+指导）
python video_dub.py input.mp4 --voice "冰糖" --context "冰冷、慵懒却极具威压的低音御姐，极慢语速" -o output.mp4
```

## 音频标签控制

预置音色和音色克隆模式支持在文本中插入标签控制语气情绪：

```bash
python video_dub.py input.mp4 --voice "冰糖" --subtitle emotion.srt -o output.mp4
```

标签示例（在 SRT 字幕文本中使用）：
```
（紧张，深呼吸）呼……冷静，冷静。（小声）哎呀，领带歪没歪？
（开心）今天天气真好！
(唱歌)原谅我这一生不羁放纵爱自由
```

## ASR 模型选择

| 模型 | 内存需求 | 速度 | 精度 | 说明 |
|------|---------|------|------|------|
| `tiny` | ~1 GB | ⚡⚡⚡ | ★★☆ | 快速测试 |
| `base` | ~1.5 GB | ⚡⚡⚡ | ★★★ | 轻量使用 |
| `small` | ~2 GB | ⚡⚡ | ★★★★ | 日常使用 |
| `medium` | ~5 GB | ⚡ | ★★★★★ | 高精度 |
| `large-v3` | ~10 GB | 🐢 | ★★★★★+ | 最高精度（默认） |
| `distil-large-v3` | ~3 GB | ⚡⚡ | ★★★★ | 推荐平衡选择 |

## 工作流程

当用户请求给视频配音时，按以下步骤执行：

```python
WORKFLOW = [
    {
        "step": 1,
        "name": "validate_input",
        "tasks": ["检查视频文件存在", "检查 FFmpeg 已安装", "检查 MIMO_API_KEY 环境变量"]
    },
    {
        "step": 2,
        "name": "extract_audio",
        "command": "ffmpeg -i {video} -vn -acodec pcm_s16le -ar 16000 -ac 1 extracted.wav",
        "tasks": ["从视频提取音轨", "转为 16kHz 单声道 WAV"]
    },
    {
        "step": 3,
        "name": "transcribe",
        "command": "faster_whisper.WhisperModel.transcribe(extracted.wav)",
        "tasks": ["从魔搭社区下载并加载 faster-whisper 本地模型", "识别语音内容", "获取带时间戳的文本片段", "检测语言"],
        "note": "完全本地运行，模型从魔搭社区下载（国内可访问），无需 VPN 和 API Key"
    },
    {
        "step": 4,
        "name": "translate",
        "condition": "target_lang is specified",
        "tasks": ["调用腾讯混元 ChatTranslations API 翻译文本", "逐片段翻译"],
        "note": "仅翻译模式需要腾讯云 SecretId/SecretKey"
    },
    {
        "step": 5,
        "name": "generate_tts",
        "command": "MiMo V2.5 TTS API (mimo-v2.5-tts / mimo-v2.5-tts-voiceclone / mimo-v2.5-tts-voicedesign)",
        "tasks": ["逐片段生成 TTS 音频", "支持预置音色/音色克隆/音色设计", "支持自然语言风格控制", "支持并发请求"],
        "note": "使用小米 MiMo 云端 API，需 MIMO_API_KEY"
    },
    {
        "step": 6,
        "name": "align_audio",
        "tasks": ["使用 FFmpeg atempo 调整每段音频时长", "对齐原始时间轴"]
    },
    {
        "step": 7,
        "name": "compose_video",
        "command": "ffmpeg amix + map",
        "tasks": ["将 TTS 音频叠加到时间轴", "可选保留背景音", "合成最终视频"]
    },
    {
        "step": 8,
        "name": "deliver_result",
        "tasks": ["确认输出文件已生成", "告知用户文件路径"]
    }
]
```

## 音频时长对齐策略

核心挑战是让 TTS 生成的音频与原始语音的时间轴对齐：

1. **faster-whisper 时间戳**：ASR 返回每段语音的精确起止时间
2. **FFmpeg atempo**：将 TTS 音频拉伸/压缩至匹配原时长（±30% 以内质量可接受）
3. **adelay 定位**：将每段 TTS 音频精确放置在原始时间位置
4. **amix 混合**：多轨音频混合为最终音轨

## 前置要求

| 依赖 | 说明 |
|------|------|
| Python >= 3.8 | 运行环境 |
| FFmpeg | 系统安装并加入 PATH |
| openai | MiMo API 客户端（pip install openai） |
| faster-whisper | 本地 ASR，首次运行自动安装 |
| modelscope | 从魔搭社区下载 ASR 模型 |
| tencentcloud-sdk-python | 腾讯云 SDK，调用混元翻译接口（仅翻译需要） |
| MIMO_API_KEY | MiMo API 密钥（[获取地址](https://platform.xiaomimimo.com/)） |
| TENCENTCLOUD_SECRET_ID / KEY | 仅翻译功能需要（腾讯云密钥） |

## 故障排除

| 问题 | 解决方案 |
|------|---------|
| MIMO_API_KEY 未设置 | 设置 `MIMO_API_KEY` 环境变量或使用 `--mimo-api-key` 参数 |
| TTS 返回错误 | 检查 API 密钥是否正确，是否已开通 MiMo TTS 服务 |
| 模型下载慢 | ASR 模型从魔搭社区下载，国内直连无需 VPN |
| 内存不足 | 使用 `--asr-model base` 或 `--asr-model distil-small.en` |
| `ffmpeg not found` | 安装 FFmpeg 并加入 PATH |
| ASR 识别不准 | 换用更大模型，或 `--source-lang` 指定语言 |
| 视频无音轨 | 使用 `--subtitle` 提供 SRT/ASS 字幕文件 |
| 音画不同步 | ASR 精度有限，尝试较短视频或手动调整 |
| 翻译缺少密钥 | 设置 `TENCENTCLOUD_SECRET_ID` 和 `TENCENTCLOUD_SECRET_KEY` 环境变量 |
| 参考音频过大 | 音色克隆参考音频不超过 10 MB，仅支持 mp3/wav |
