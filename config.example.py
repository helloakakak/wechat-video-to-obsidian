"""
视频号转 Obsidian 配置文件
复制此文件为 config.py 并修改路径
"""
from pathlib import Path
import os
import sys

# ============================================================
# 基础配置
# ============================================================

# Obsidian vault 路径
OBSIDIAN_PATH = Path(r"F:\obsidian\彭江华的第二大脑")

# 临时文件目录
TEMP_PATH = Path(__file__).parent / "temp"

# Whisper 模型：tiny < base < small < medium < large
WHISPER_MODEL = "base"

# Python 解释器（用于子进程）
PYTHON_PATH = sys.executable

# ============================================================
# MITM 抓包配置
# ============================================================

# 代理端口
PROXY_PORT = 8080

# 抓包超时（秒）
SNIFF_TIMEOUT = 300

# 是否自动下载
AUTO_DOWNLOAD = False

# ============================================================
# 初始化
# ============================================================

TEMP_PATH.mkdir(parents=True, exist_ok=True)
OBSIDIAN_PATH.mkdir(parents=True, exist_ok=True)


def setup_ffmpeg():
    """自动配置 FFmpeg"""
    try:
        import imageio_ffmpeg
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        ffmpeg_dir = Path(ffmpeg_path).parent
        os.environ['PATH'] = str(ffmpeg_dir) + os.pathsep + os.environ['PATH']
        return True
    except Exception:
        print("⚠️  无法自动配置 FFmpeg")
        return False


setup_ffmpeg()
