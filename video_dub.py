#!/usr/bin/env python3
"""MiMo V2.5 TTS Video Dubbing Skill — AI Agent 自动给视频配音

通过 faster-whisper 本地 ASR 提取视频原文，MiMo V2.5 TTS 生成新配音，
FFmpeg 合成输出视频。支持预置音色、音色克隆、音色设计、翻译配音。

无需 VPN，无需本地 TTS 服务，语音识别完全本地运行。
ASR 模型从魔搭社区（ModelScope）下载，TTS 使用小米 MiMo API。

Usage:
    # 替换配音（预置音色 冰糖）
    python video_dub.py input.mp4 -o output.mp4

    # 指定预置音色
    python video_dub.py input.mp4 --voice "茉莉" -o output.mp4

    # 翻译配音（中文→英文）
    python video_dub.py input.mp4 --target-lang en -o output.mp4

    # 克隆参考音色
    python video_dub.py input.mp4 --ref-audio speaker.wav -o output.mp4

    # 音色设计（文本描述生成音色）
    python video_dub.py input.mp4 --context "中年男性，沉稳有力" -o output.mp4

    # 自然语言风格控制
    python video_dub.py input.mp4 --voice "冰糖" --context "用温柔的语气，语速稍慢" -o output.mp4

Dependencies: openai, faster-whisper, modelscope (auto-installed on first run).
Requires: Python >= 3.8, FFmpeg installed on system
Environment: MIMO_API_KEY (MiMo API 密钥)
"""

from __future__ import annotations

import argparse
import base64
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# ── Auto-install dependencies ──────────────────────────────────
REQUIRED_PACKAGES = ["openai", "faster-whisper", "modelscope", "tencentcloud-sdk-python"]


def _ensure_deps() -> None:
    missing = []
    for pkg in REQUIRED_PACKAGES:
        mod_name = {
            "faster-whisper": "faster_whisper",
            "tencentcloud-sdk-python": "tencentcloud",
        }.get(pkg, pkg)
        try:
            importlib.import_module(mod_name)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"[VideoDub] 正在安装缺失依赖: {', '.join(missing)} ...")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--break-system-packages", *missing, "-q"]
        )
        print("[VideoDub] 依赖安装完成。")


_ensure_deps()

from openai import OpenAI  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402
from modelscope.hub.snapshot_download import snapshot_download  # noqa: E402

# ── Defaults ──────────────────────────────────────────────────
DEFAULT_MIMO_API_BASE = "https://api.xiaomimimo.com/v1"
DEFAULT_TTS_MODEL = "mimo-v2.5-tts"
DEFAULT_VOICE = "冰糖"
DEFAULT_ASR_MODEL = "large-v3"
DEFAULT_ASR_DEVICE = "cpu"
DEFAULT_ASR_COMPUTE_TYPE = "int8"
DEFAULT_OUTPUT = "output_dubbed.mp4"
DEFAULT_CONCURRENCY = 5

# MiMo V2.5 TTS preset voices
PRESET_VOICES = ["冰糖", "茉莉", "苏打", "白桦", "Mia", "Chloe", "Milo", "Dean"]

# Available faster-whisper models (size → approximate VRAM/RAM needed)
ASR_MODEL_SIZES = {
    "tiny": "~1 GB",
    "tiny.en": "~1 GB",
    "base": "~1.5 GB",
    "base.en": "~1.5 GB",
    "small": "~2 GB",
    "small.en": "~2 GB",
    "medium": "~5 GB",
    "medium.en": "~5 GB",
    "large-v1": "~10 GB",
    "large-v2": "~10 GB",
    "large-v3": "~10 GB",
    "distil-large-v3": "~3 GB",
    "distil-medium.en": "~1.5 GB",
    "distil-small.en": "~1 GB",
}

# ModelScope model ID mapping (faster-whisper model name → ModelScope repo)
MODELSCOPE_MODELS = {
    "tiny": "Systran/faster-whisper-tiny",
    "tiny.en": "Systran/faster-whisper-tiny.en",
    "base": "Systran/faster-whisper-base",
    "base.en": "Systran/faster-whisper-base.en",
    "small": "Systran/faster-whisper-small",
    "small.en": "Systran/faster-whisper-small.en",
    "medium": "Systran/faster-whisper-medium",
    "medium.en": "Systran/faster-whisper-medium.en",
    "large-v1": "Systran/faster-whisper-large-v1",
    "large-v2": "Systran/faster-whisper-large-v2",
    "large-v3": "Systran/faster-whisper-large-v3",
    "distil-large-v3": "Systran/faster-distil-whisper-large-v3",
    "distil-medium.en": "Systran/faster-whisper-distil-medium.en",
    "distil-small.en": "Systran/faster-whisper-distil-small.en",
}


# ── Utility ───────────────────────────────────────────────────
def _download_from_modelscope(model_size: str) -> str:
    """Download faster-whisper model from ModelScope (魔搭社区).

    Returns the local path to the downloaded model directory.
    Models are cached by ModelScope SDK under ~/.cache/modelscope/.
    """
    model_id = MODELSCOPE_MODELS.get(model_size)
    if model_id is None:
        print(f"[VideoDub] 错误: 未知 ASR 模型 '{model_size}'，无对应 ModelScope 模型")
        sys.exit(1)

    print(f"[VideoDub] 从魔搭社区下载模型: {model_id} ...")
    local_dir = snapshot_download(model_id)
    print(f"[VideoDub] 模型已缓存到: {local_dir}")
    return local_dir


def _check_ffmpeg() -> None:
    if not shutil.which("ffmpeg"):
        print("[VideoDub] 错误: 未找到 ffmpeg，请先安装 FFmpeg 并加入 PATH")
        sys.exit(1)


def _run_ffmpeg(cmd: list[str], label: str = "") -> None:
    """Run an FFmpeg command with error handling."""
    if label:
        print(f"[VideoDub] {label} ...")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[VideoDub] FFmpeg 错误: {result.stderr[:500]}")
        sys.exit(1)


def _get_audio_duration(path: str) -> float:
    """Get audio duration in seconds using ffprobe."""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return float(result.stdout.strip())


def _adjust_audio_duration(input_path: str, output_path: str, target_duration: float) -> None:
    """Adjust audio speed to match target duration using FFmpeg atempo filter."""
    current_duration = _get_audio_duration(input_path)
    if current_duration <= 0:
        shutil.copy2(input_path, output_path)
        return

    ratio = current_duration / target_duration

    # If within 3% tolerance, just copy
    if abs(ratio - 1.0) < 0.03:
        shutil.copy2(input_path, output_path)
        return

    filters = []
    remaining = ratio
    while remaining > 2.0:
        filters.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        filters.append("atempo=0.5")
        remaining /= 0.5
    filters.append(f"atempo={remaining:.4f}")

    filter_str = ",".join(filters)
    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-filter:a", filter_str,
        "-vn", output_path,
    ]
    _run_ffmpeg(cmd, f"调整音频时长 (×{1/ratio:.2f})")


# ── Step 1: Extract audio from video ──────────────────────────
def extract_audio(video_path: str, output_path: str) -> bool:
    """Extract audio track from video as WAV for ASR.

    Returns True if audio was extracted, False if video has no audio track.
    """
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-vn", "-acodec", "pcm_s16le",
        "-ar", "16000", "-ac", "1",
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        if "does not contain any stream" in result.stderr or "Audio stream" not in result.stderr:
            print("[VideoDub] 视频无音轨，将使用字幕/文本模式")
            return False
        print(f"[VideoDub] FFmpeg 错误: {result.stderr[:500]}")
        sys.exit(1)
    print("[VideoDub] 提取视频音轨 ...")
    return True


# ── Step 2a: Parse SRT/ASS subtitle ────────────────────────────
def parse_srt(srt_path: str) -> list[dict]:
    """Parse SRT subtitle file into segments with start/end timestamps."""
    import re

    with open(srt_path, "r", encoding="utf-8") as f:
        content = f.read()

    segments = []
    pattern = re.compile(
        r"(\d+)\s*\n"
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*"
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*\n"
        r"((?:.*(?:\n|$))+?)",
        re.MULTILINE,
    )

    for m in pattern.finditer(content):
        start = (
            int(m.group(2)) * 3600 + int(m.group(3)) * 60
            + int(m.group(4)) + int(m.group(5)) / 1000
        )
        end = (
            int(m.group(6)) * 3600 + int(m.group(7)) * 60
            + int(m.group(8)) + int(m.group(9)) / 1000
        )
        text = m.group(10).strip().replace("\n", " ")
        if text:
            segments.append({"start": start, "end": end, "text": text})

    return segments


def parse_ass(ass_path: str) -> list[dict]:
    """Parse ASS/SSA subtitle file into segments with start/end timestamps."""
    import re

    with open(ass_path, "r", encoding="utf-8") as f:
        content = f.read()

    segments = []
    pattern = re.compile(
        r"Dialogue:\s*\d+,"
        r"(\d):(\d{2}):(\d{2})\.(\d{2}),"
        r"(\d):(\d{2}):(\d{2})\.(\d{2}),"
        r"[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,(.*)",
    )

    for m in pattern.finditer(content):
        start = (
            int(m.group(1)) * 3600 + int(m.group(2)) * 60
            + int(m.group(3)) + int(m.group(4)) / 100
        )
        end = (
            int(m.group(5)) * 3600 + int(m.group(6)) * 60
            + int(m.group(7)) + int(m.group(8)) / 100
        )
        text = re.sub(r"\{[^}]*\}", "", m.group(9)).strip().replace("\\N", " ").replace("\\n", " ")
        if text:
            segments.append({"start": start, "end": end, "text": text})

    return segments


def parse_subtitle(subtitle_path: str) -> list[dict]:
    """Auto-detect subtitle format and parse."""
    ext = subtitle_path.lower().rsplit(".", 1)[-1]

    if ext == "srt":
        segments = parse_srt(subtitle_path)
    elif ext in ("ass", "ssa"):
        segments = parse_ass(subtitle_path)
    else:
        print(f"[VideoDub] 错误: 不支持的字幕格式 .{ext}，请使用 .srt 或 .ass")
        sys.exit(1)

    if not segments:
        print(f"[VideoDub] 错误: 字幕文件为空或解析失败 → {subtitle_path}")
        sys.exit(1)

    print(f"[VideoDub] 字幕解析完成: {len(segments)} 个片段")
    for i, seg in enumerate(segments):
        print(f"  [{seg['start']:.1f}s - {seg['end']:.1f}s] {seg['text']}")

    return segments


# ── Step 2b: ASR with faster-whisper (local) ────────────────────
def transcribe_audio(
    audio_path: str,
    model_size: str,
    device: str,
    compute_type: str,
    language: str | None,
) -> list[dict]:
    """Transcribe audio using faster-whisper locally.

    No API key needed. No internet required (after model downloaded).
    Model is downloaded from ModelScope (魔搭社区) on first use and cached locally.
    """
    print(f"[VideoDub] 加载 faster-whisper 模型: {model_size} (device={device}, compute_type={compute_type}) ...")

    model_path = _download_from_modelscope(model_size)
    model = WhisperModel(model_path, device=device, compute_type=compute_type)

    print(f"[VideoDub] 使用 faster-whisper 识别语音 ...")

    segments_iter, info = model.transcribe(
        audio_path,
        language=language,
        beam_size=5,
        vad_filter=True,
        vad_parameters=dict(
            min_silence_duration_ms=500,
            speech_pad_ms=200,
        ),
    )

    segments = []
    for seg in segments_iter:
        segments.append({
            "start": seg.start,
            "end": seg.end,
            "text": seg.text.strip(),
        })

    detected_lang = info.language
    lang_prob = info.language_probability
    print(f"[VideoDub] 检测到语言: {detected_lang} (置信度: {lang_prob:.1%})")
    print(f"[VideoDub] 识别完成: {len(segments)} 个片段")
    for i, seg in enumerate(segments):
        print(f"  [{seg['start']:.1f}s - {seg['end']:.1f}s] {seg['text']}")

    return segments


# ── Step 3: Translate text (optional) ─────────────────────────
def translate_segments(
    segments: list[dict],
    target_lang: str,
    source_lang: str | None,
    translate_model: str,
    secret_id: str,
    secret_key: str,
) -> list[dict]:
    """Translate segment texts using Tencent Hunyuan ChatTranslations API."""
    import json as _json

    try:
        from tencentcloud.common import credential as _cred
        from tencentcloud.common.profile.client_profile import ClientProfile as _CP
        from tencentcloud.common.profile.http_profile import HttpProfile as _HP
        from tencentcloud.hunyuan.v20230901 import hunyuan_client as _hc
        from tencentcloud.hunyuan.v20230901 import models as _hm
    except ImportError:
        print("[VideoDub] 翻译功能需要 tencentcloud-sdk-python 库，正在安装 ...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--break-system-packages", "tencentcloud-sdk-python", "-q"])
        from tencentcloud.common import credential as _cred
        from tencentcloud.common.profile.client_profile import ClientProfile as _CP
        from tencentcloud.common.profile.http_profile import HttpProfile as _HP
        from tencentcloud.hunyuan.v20230901 import hunyuan_client as _hc
        from tencentcloud.hunyuan.v20230901 import models as _hm

    print(f"[VideoDub] 翻译文本 → {target_lang} (模型: {translate_model}) ...")

    cred = _cred.Credential(secret_id, secret_key)
    http_profile = _HP(endpoint="hunyuan.tencentcloudapi.com")
    client_profile = _CP(httpProfile=http_profile)
    client = _hc.HunyuanClient(cred, "", client_profile)

    translated_count = 0
    new_segments = []
    for seg in segments:
        text = seg["text"].strip()
        if not text:
            new_segments.append(dict(seg))
            continue

        try:
            req = _hm.ChatTranslationsRequest()
            params = {
                "Model": translate_model,
                "Text": text,
                "Source": source_lang or "",
                "Target": target_lang,
            }
            req.from_json_string(_json.dumps(params))

            resp = client.ChatTranslations(req)
            resp_data = _json.loads(resp.to_json_string())
            translated_text = resp_data["Choices"][0]["Message"]["Content"].strip()

            new_seg = dict(seg)
            new_seg["text"] = translated_text
            new_segments.append(new_seg)
            translated_count += 1
        except Exception as e:
            print(f"[VideoDub] 翻译片段失败，保留原文: \"{text[:30]}...\" → {e}")
            new_segments.append(dict(seg))

    print(f"[VideoDub] 翻译完成: {translated_count}/{len(segments)} 个片段已翻译")
    return new_segments


# ── Step 4: Generate TTS audio for each segment (MiMo V2.5) ───
def _build_mimo_client(api_key: str, api_base: str) -> OpenAI:
    """Build an OpenAI client configured for MiMo API."""
    return OpenAI(api_key=api_key, base_url=api_base)


def _encode_voice_file(file_path: str) -> str:
    """Encode a voice sample file to base64 data URL (for voiceclone)."""
    path = Path(file_path)
    if not path.exists():
        print(f"[VideoDub] 错误: 参考音频文件不存在 → {file_path}")
        sys.exit(1)

    suffix = path.suffix.lower()
    mime_map = {".mp3": "audio/mpeg", ".wav": "audio/wav"}
    mime_type = mime_map.get(suffix)
    if not mime_type:
        print(f"[VideoDub] 错误: 不支持的音频格式 {suffix}，请使用 mp3 或 wav")
        sys.exit(1)

    data = path.read_bytes()
    if len(data) > 10 * 1024 * 1024:
        print("[VideoDub] 错误: 参考音频文件过大（最大 10 MB）")
        sys.exit(1)

    b64 = base64.b64encode(data).decode("utf-8")
    return f"data:{mime_type};base64,{b64}"


def generate_tts_segment(
    text: str,
    output_path: str,
    ref_audio: str | None,
    voice: str,
    context: str,
    tts_mode: str,
    client: OpenAI,
) -> bool:
    """Generate TTS for a single segment using MiMo V2.5 API. Returns True on success.

    tts_mode: 'preset' | 'voicedesign' | 'voiceclone'
    """
    try:
        messages = []
        if tts_mode == "voiceclone":
            # Voice clone mode
            if context:
                messages.append({"role": "user", "content": context})
            messages.append({"role": "assistant", "content": text})

            # Encode ref audio
            if ref_audio and not ref_audio.startswith(("http://", "https://", "data:")):
                voice_data = _encode_voice_file(ref_audio)
            elif ref_audio:
                # URL or data URL — need to download and re-encode for MiMo
                # MiMo voiceclone requires base64 data URL
                voice_data = ref_audio
            else:
                print("[VideoDub] 错误: 音色克隆模式需要提供参考音频 (--ref-audio)")
                return False

            completion = client.chat.completions.create(
                model="mimo-v2.5-tts-voiceclone",
                messages=messages,
                audio={"format": "wav", "voice": voice_data},
            )

        elif tts_mode == "voicedesign":
            # Voice design mode — context is required for voice description
            if not context:
                context = "青年女性，声音清晰自然，语速适中"
            messages.append({"role": "user", "content": context})
            messages.append({"role": "assistant", "content": text})

            completion = client.chat.completions.create(
                model="mimo-v2.5-tts-voicedesign",
                messages=messages,
                audio={"format": "wav"},
            )

        else:
            # Preset voice mode (default)
            if context:
                messages.append({"role": "user", "content": context})
            messages.append({"role": "assistant", "content": text})

            completion = client.chat.completions.create(
                model="mimo-v2.5-tts",
                messages=messages,
                audio={"format": "wav", "voice": voice},
            )

        message = completion.choices[0].message
        if message.audio is None or not getattr(message.audio, "data", None):
            print(f"[VideoDub] TTS 未返回音频数据: {text[:50]}...")
            return False

        audio_bytes = base64.b64decode(message.audio.data)
        with open(output_path, "wb") as f:
            f.write(audio_bytes)
        return True

    except Exception as e:
        print(f"[VideoDub] TTS 异常: {e}")
        return False


def generate_tts_batch(
    segments: list[dict],
    work_dir: str,
    ref_audio: str | None,
    voice: str,
    context: str,
    tts_mode: str,
    client: OpenAI,
) -> list[str | None]:
    """Generate TTS for all segments using MiMo V2.5 API."""
    audio_files = []
    total = len(segments)

    for i, seg in enumerate(segments):
        print(f"[VideoDub] 生成 TTS [{i+1}/{total}]: {seg['text'][:50]}...")
        out_path = os.path.join(work_dir, f"tts_{i:04d}.wav")

        success = generate_tts_segment(
            text=seg["text"],
            output_path=out_path,
            ref_audio=ref_audio,
            voice=voice,
            context=context,
            tts_mode=tts_mode,
            client=client,
        )

        if success:
            audio_files.append(out_path)
        else:
            print(f"[VideoDub] 警告: 片段 {i} 生成失败，将跳过")
            audio_files.append(None)

    return audio_files


# ── Step 5: Adjust and align audio segments ───────────────────
def align_audio_segments(
    segments: list[dict],
    audio_files: list[str | None],
    work_dir: str,
) -> list[str | None]:
    """Adjust each TTS audio to match the original segment duration."""
    aligned_files = []

    for i, (seg, audio_path) in enumerate(zip(segments, audio_files)):
        if audio_path is None:
            aligned_files.append(None)
            continue

        target_duration = seg["end"] - seg["start"]
        aligned_path = os.path.join(work_dir, f"aligned_{i:04d}.wav")

        _adjust_audio_duration(audio_path, aligned_path, target_duration)
        aligned_files.append(aligned_path)

    return aligned_files


# ── Step 6: Compose final video with FFmpeg ───────────────────
def compose_video(
    video_path: str,
    segments: list[dict],
    aligned_files: list[str | None],
    output_path: str,
    work_dir: str,
    keep_original_bg: bool,
    bg_volume: float,
) -> None:
    """Compose the final dubbed video using FFmpeg."""
    print("[VideoDub] 合成最终视频 ...")

    # Step 6a: Create video with no audio
    video_no_audio = os.path.join(work_dir, "video_no_audio.mp4")
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-c:v", "copy", "-an",
        video_no_audio,
    ]
    _run_ffmpeg(cmd, "移除原视频音轨")

    # Step 6b: Build concatenated TTS audio with proper timing
    video_duration = _get_audio_duration(video_path)
    silence_path = os.path.join(work_dir, "silence.wav")
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono",
        "-t", str(video_duration),
        "-c:a", "pcm_s16le",
        silence_path,
    ]
    _run_ffmpeg(cmd, "生成静音基底")

    # Step 6c: Overlay each TTS segment at the correct position
    inputs = ["-i", video_no_audio, "-i", silence_path]
    filter_parts = ["[1:a]acopy[base]"]
    input_idx = 2

    mix_inputs = ["[base]"]
    for i, (seg, audio_path) in enumerate(zip(segments, aligned_files)):
        if audio_path is None:
            continue

        inputs.extend(["-i", audio_path])
        delay_ms = int(seg["start"] * 1000)
        filter_parts.append(
            f"[{input_idx}:a]adelay={delay_ms}|{delay_ms},acopy[d{i}]"
        )
        mix_inputs.append(f"[d{i}]")
        input_idx += 1

    # Mix all audio streams
    n_inputs = len(mix_inputs)
    mix_str = "".join(mix_inputs)
    filter_parts.append(
        f"{mix_str}amix=inputs={n_inputs}:duration=longest:dropout_transition=0[aout]"
    )

    filter_complex = ";".join(filter_parts)

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        output_path,
    ]

    if keep_original_bg:
        print("[VideoDub] 保留原始背景音 ...")
        bg_audio = os.path.join(work_dir, "original_bg.wav")
        cmd_bg = [
            "ffmpeg", "-y", "-i", video_path,
            "-vn", "-acodec", "pcm_s16le",
            "-ar", "24000", "-ac", "1",
            bg_audio,
        ]
        _run_ffmpeg(cmd_bg, "提取原始背景音")

        bg_low = os.path.join(work_dir, "bg_low.wav")
        cmd_vol = [
            "ffmpeg", "-y", "-i", bg_audio,
            "-filter:a", f"volume={bg_volume}",
            bg_low,
        ]
        _run_ffmpeg(cmd_vol, f"降低背景音量 (×{bg_volume})")

        inputs_bg = ["-i", video_no_audio, "-i", silence_path, "-i", bg_low]
        filter_parts_bg = ["[1:a]acopy[base]", "[2:a]acopy[bg]"]
        input_idx_bg = 3

        mix_inputs_bg = ["[base]", "[bg]"]
        for i, (seg, audio_path) in enumerate(zip(segments, aligned_files)):
            if audio_path is None:
                continue

            inputs_bg.extend(["-i", audio_path])
            delay_ms = int(seg["start"] * 1000)
            filter_parts_bg.append(
                f"[{input_idx_bg}:a]adelay={delay_ms}|{delay_ms},acopy[d{i}]"
            )
            mix_inputs_bg.append(f"[d{i}]")
            input_idx_bg += 1

        n_bg = len(mix_inputs_bg)
        mix_str_bg = "".join(mix_inputs_bg)
        filter_parts_bg.append(
            f"{mix_str_bg}amix=inputs={n_bg}:duration=longest:dropout_transition=0[aout]"
        )

        filter_complex_bg = ";".join(filter_parts_bg)

        cmd = [
            "ffmpeg", "-y",
            *inputs_bg,
            "-filter_complex", filter_complex_bg,
            "-map", "0:v",
            "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            output_path,
        ]

    _run_ffmpeg(cmd, "合成最终视频")
    print(f"[VideoDub] 完成! 输出文件: {output_path}")


# ── TTS Mode Detection ─────────────────────────────────────────
def _detect_tts_mode(ref_audio: str | None, voice: str | None, context: str | None) -> str:
    """Auto-detect TTS mode based on provided parameters.

    Returns: 'preset' | 'voiceclone' | 'voicedesign'

    Logic:
    - If --ref-audio is provided → voiceclone
    - If --context is provided (without --ref-audio) → voicedesign
    - Otherwise → preset (default)
    """
    if ref_audio:
        return "voiceclone"
    if context and (voice is None or voice == DEFAULT_VOICE):
        # If user provides context but uses default voice, could be voice design intent
        # But we default to preset mode — user can override with --tts-mode
        return "preset"
    return "preset"


# ── Main Pipeline ─────────────────────────────────────────────
def run_pipeline(
    video_path: str,
    output_path: str,
    subtitle_path: str | None,
    target_lang: str | None,
    source_lang: str | None,
    ref_audio: str | None,
    voice: str,
    context: str,
    tts_mode: str,
    mimo_api_key: str,
    mimo_api_base: str,
    asr_model: str,
    asr_device: str,
    asr_compute_type: str,
    translate_model: str,
    translate_secret_id: str,
    translate_secret_key: str,
    keep_original_bg: bool,
    bg_volume: float,
    concurrency: int,
) -> None:
    """Execute the full video dubbing pipeline."""
    if not os.path.exists(video_path):
        print(f"[VideoDub] 错误: 视频文件不存在 → {video_path}")
        sys.exit(1)

    if subtitle_path and not os.path.exists(subtitle_path):
        print(f"[VideoDub] 错误: 字幕文件不存在 → {subtitle_path}")
        sys.exit(1)

    _check_ffmpeg()

    # Auto-detect TTS mode if set to 'auto'
    if tts_mode == "auto":
        tts_mode = _detect_tts_mode(ref_audio, voice, context)
        print(f"[VideoDub] 自动检测 TTS 模式: {tts_mode}")

    # Mode display names
    mode_names = {
        "preset": "预置音色",
        "voicedesign": "音色设计",
        "voiceclone": "音色克隆",
    }

    print("=" * 60)
    print("  MiMo V2.5 TTS Video Dubbing Pipeline")
    print("=" * 60)
    print(f"  输入视频:    {video_path}")
    print(f"  输出路径:    {output_path}")
    if subtitle_path:
        print(f"  字幕文件:    {subtitle_path}")
    if target_lang:
        print(f"  目标语言:    {target_lang}")
    print(f"  TTS 模式:    {tts_mode} ({mode_names.get(tts_mode, tts_mode)})")
    if tts_mode == "preset":
        print(f"  预置音色:    {voice}")
    if ref_audio:
        print(f"  参考音色:    {ref_audio}")
    if context:
        print(f"  风格控制:    {context}")
    if subtitle_path:
        print(f"  字幕模式:    是")
    else:
        print(f"  ASR 模型:    {asr_model} ({asr_device}/{asr_compute_type})")
    if target_lang:
        print(f"  翻译模型:    {translate_model}")
    print("=" * 60)

    # Build MiMO API client
    client = _build_mimo_client(mimo_api_key, mimo_api_base)

    with tempfile.TemporaryDirectory(prefix="videodub_") as work_dir:
        segments = []

        # Step 1: Get segments from subtitle or ASR
        if subtitle_path:
            print("[VideoDub] 模式: 字幕驱动（跳过 ASR）")
            segments = parse_subtitle(subtitle_path)
        else:
            audio_path = os.path.join(work_dir, "extracted.wav")
            has_audio = extract_audio(video_path, audio_path)

            if has_audio:
                segments = transcribe_audio(
                    audio_path,
                    model_size=asr_model,
                    device=asr_device,
                    compute_type=asr_compute_type,
                    language=source_lang,
                )
                if not segments:
                    print("[VideoDub] 错误: 未识别到语音内容，可尝试使用 --subtitle 参数提供字幕文件")
                    sys.exit(1)
            else:
                print("[VideoDub] 错误: 视频无音轨且未提供字幕文件")
                print("[VideoDub] 请使用 --subtitle 参数提供 SRT/ASS 字幕文件")
                sys.exit(1)

        # Step 2: Translate (optional)
        if target_lang:
            segments = translate_segments(
                segments, target_lang, source_lang,
                translate_model, translate_secret_id, translate_secret_key,
            )

        # Step 3: Generate TTS for each segment
        tts_files = generate_tts_batch(
            segments=segments,
            work_dir=work_dir,
            ref_audio=ref_audio,
            voice=voice,
            context=context,
            tts_mode=tts_mode,
            client=client,
        )

        # Step 4: Align audio durations
        aligned_files = align_audio_segments(segments, tts_files, work_dir)

        # Step 5: Compose final video
        compose_video(
            video_path=video_path,
            segments=segments,
            aligned_files=aligned_files,
            output_path=output_path,
            work_dir=work_dir,
            keep_original_bg=keep_original_bg,
            bg_volume=bg_volume,
        )

    print("\n[VideoDub] 配音完成!")


# ── CLI ───────────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="MiMo V2.5 TTS 视频自动配音 — AI Agent Skill（本地 ASR + MiMo TTS，无需 VPN）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
示例:
  # 预置音色配音（默认音色 冰糖）
  %(prog)s input.mp4 -o output.mp4

  # 指定预置音色
  %(prog)s input.mp4 --voice "茉莉" -o output.mp4

  # 克隆参考音色
  %(prog)s input.mp4 --ref-audio speaker.wav -o output.mp4

  # 音色设计（文本描述生成音色）
  %(prog)s input.mp4 --tts-mode voicedesign --context "中年男性，沉稳有力" -o output.mp4

  # 自然语言风格控制
  %(prog)s input.mp4 --voice "冰糖" --context "用温柔的语气，语速稍慢" -o output.mp4

  # 无音频视频，使用字幕文件配音
  %(prog)s input.mp4 --subtitle subtitles.srt -o output.mp4

  # 翻译配音（中文→英文，需要翻译 API）
  %(prog)s input.mp4 --target-lang en -o output.mp4

  # 保留原始背景音
  %(prog)s input.mp4 --keep-bg -o output.mp4

  # 使用 GPU 加速 ASR（需 CUDA）
  %(prog)s input.mp4 --asr-device cuda -o output.mp4

  # 使用轻量模型（低内存）
  %(prog)s input.mp4 --asr-model base -o output.mp4

可用预置音色: {', '.join(PRESET_VOICES)}
可用 ASR 模型: {', '.join(ASR_MODEL_SIZES.keys())}
        """,
    )

    # Required
    p.add_argument("video", help="输入视频文件路径")
    p.add_argument("-o", "--output", default=DEFAULT_OUTPUT, help=f"输出视频文件路径 (默认: {DEFAULT_OUTPUT})")

    # Language
    p.add_argument("--target-lang", default=None, help="目标语言代码 (如 en, ja, ko)，指定后启用翻译配音")
    p.add_argument("--source-lang", default=None, help="源语言代码 (如 zh, en)，不指定则自动检测")

    # Voice / TTS mode
    p.add_argument("--voice", default=DEFAULT_VOICE, choices=PRESET_VOICES,
                   help=f"预置音色 (默认: {DEFAULT_VOICE})")
    p.add_argument("--ref-audio", default=None, help="参考音频文件路径 (用于音色克隆，自动切换到 voiceclone 模式)")
    p.add_argument("--context", default=None, help="自然语言风格控制指令 / 音色描述（导演模式）")
    p.add_argument("--tts-mode", default="auto", choices=["auto", "preset", "voicedesign", "voiceclone"],
                   help="TTS 模式: auto(自动) / preset(预置音色) / voicedesign(音色设计) / voiceclone(音色克隆)")
    p.add_argument("--subtitle", default=None, help="字幕文件路径 (.srt/.ass)，提供后跳过 ASR，适合无音频视频")

    # MiMo API
    p.add_argument("--mimo-api-key", default=None, help="MiMo API 密钥 (默认: MIMO_API_KEY 环境变量)")
    p.add_argument("--mimo-api-base", default=DEFAULT_MIMO_API_BASE, help=f"MiMo API 地址 (默认: {DEFAULT_MIMO_API_BASE})")

    # ASR (faster-whisper local)
    p.add_argument("--asr-model", default=DEFAULT_ASR_MODEL, help=f"faster-whisper 模型大小 (默认: {DEFAULT_ASR_MODEL})")
    p.add_argument("--asr-device", default=DEFAULT_ASR_DEVICE, help=f"推理设备 cpu/cuda (默认: {DEFAULT_ASR_DEVICE})")
    p.add_argument("--asr-compute-type", default=DEFAULT_ASR_COMPUTE_TYPE, help=f"计算精度 int8/float16/float32 (默认: {DEFAULT_ASR_COMPUTE_TYPE})")

    # Translation (Tencent Hunyuan ChatTranslations API, only needed when --target-lang is specified)
    p.add_argument("--translate-model", default="hunyuan-translation-lite", help="翻译模型 (默认: hunyuan-translation-lite)")
    p.add_argument("--translate-secret-id", default=None, help="腾讯云 SecretId (默认: TENCENTCLOUD_SECRET_ID 环境变量)")
    p.add_argument("--translate-secret-key", default=None, help="腾讯云 SecretKey (默认: TENCENTCLOUD_SECRET_KEY 环境变量)")

    # Mixing
    p.add_argument("--keep-bg", action="store_true", help="保留原始背景音（降低音量混入）")
    p.add_argument("--bg-volume", type=float, default=0.2, help="保留背景音的音量比例 0.0-1.0 (默认: 0.2)")

    # Performance
    p.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY, help=f"TTS 并发数 (默认: {DEFAULT_CONCURRENCY})")

    return p


def main() -> None:
    if sys.version_info < (3, 8):
        print(f"[VideoDub] 错误: 需要 Python >= 3.8，当前版本 {sys.version}")
        sys.exit(1)

    args = build_parser().parse_args()

    # MiMo API key
    mimo_api_key = args.mimo_api_key or os.environ.get("MIMO_API_KEY", "")
    if not mimo_api_key:
        print("[VideoDub] 错误: 需要提供 MiMo API 密钥")
        print("[VideoDub] 请通过 --mimo-api-key 参数或 MIMO_API_KEY 环境变量提供")
        print("[VideoDub] 获取 API 密钥: https://platform.xiaomimimo.com/")
        sys.exit(1)

    # Translation credentials
    translate_secret_id = args.translate_secret_id or os.environ.get("TENCENTCLOUD_SECRET_ID", "")
    translate_secret_key = args.translate_secret_key or os.environ.get("TENCENTCLOUD_SECRET_KEY", "")
    if args.target_lang and (not translate_secret_id or not translate_secret_key):
        print("[VideoDub] 警告: 翻译功能需要腾讯云密钥，请通过 --translate-secret-id/--translate-secret-key 或 TENCENTCLOUD_SECRET_ID/TENCENTCLOUD_SECRET_KEY 环境变量提供")
        print("[VideoDub] 如果只需替换配音（不翻译），请去掉 --target-lang 参数")

    # Validate ref-audio for voiceclone
    if args.tts_mode == "voiceclone" and not args.ref_audio:
        print("[VideoDub] 错误: 音色克隆模式需要提供参考音频 (--ref-audio)")
        sys.exit(1)

    # Validate context for voicedesign
    if args.tts_mode == "voicedesign" and not args.context:
        print("[VideoDub] 错误: 音色设计模式需要提供音色描述 (--context)")
        sys.exit(1)

    run_pipeline(
        video_path=args.video,
        output_path=args.output,
        subtitle_path=args.subtitle,
        target_lang=args.target_lang,
        source_lang=args.source_lang,
        ref_audio=args.ref_audio,
        voice=args.voice,
        context=args.context or "",
        tts_mode=args.tts_mode,
        mimo_api_key=mimo_api_key,
        mimo_api_base=args.mimo_api_base,
        asr_model=args.asr_model,
        asr_device=args.asr_device,
        asr_compute_type=args.asr_compute_type,
        translate_model=args.translate_model,
        translate_secret_id=translate_secret_id,
        translate_secret_key=translate_secret_key,
        keep_original_bg=args.keep_bg,
        bg_volume=args.bg_volume,
        concurrency=args.concurrency,
    )


if __name__ == "__main__":
    main()
