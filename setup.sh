#!/usr/bin/env bash
# MiMo V2.5 TTS Video Dub Skill — 安装脚本 (Linux/macOS)

set -e

echo "[VideoDub] 检查 Python 版本 ..."
if python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"; then
    echo "[VideoDub] Python 版本: $(python3 --version)"
else
    echo "[VideoDub] 错误: 需要 Python >= 3.8"
    exit 1
fi

echo "[VideoDub] 检查 FFmpeg ..."
if command -v ffmpeg &> /dev/null; then
    echo "[VideoDub] FFmpeg 版本: $(ffmpeg -version | head -1)"
else
    echo "[VideoDub] 警告: 未找到 FFmpeg，请安装后加入 PATH"
    echo "  macOS:  brew install ffmpeg"
    echo "  Ubuntu: sudo apt install ffmpeg"
fi

echo "[VideoDub] 安装 Python 依赖 ..."
pip3 install openai faster-whisper modelscope tencentcloud-sdk-python -q

echo ""
echo "[VideoDub] 安装完成!"
echo ""
echo "环境变量说明:"
echo "  MIMO_API_KEY            MiMo API 密钥（必需）"
echo "  TENCENTCLOUD_SECRET_ID  腾讯云 SecretId（仅翻译需要）"
echo "  TENCENTCLOUD_SECRET_KEY 腾讯云 SecretKey（仅翻译需要）"
echo ""
echo "获取 MiMo API Key: https://platform.xiaomimimo.com/"
echo ""
echo "ASR 模型说明:"
echo "  首次运行时会从魔搭社区（ModelScope）自动下载 faster-whisper 模型"
echo "  模型缓存到 ~/.cache/modelscope/，国内直连无需 VPN"
echo ""
echo "使用方法:"
echo "  python3 video_dub.py input.mp4 -o output.mp4"
