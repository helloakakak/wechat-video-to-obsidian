#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频号 → Obsidian 笔记

核心链路：
  视频号链接/本地视频 → 获取视频 → 提取音频 → Whisper 语音识别 → 错字修正 → Obsidian 笔记

复用 douyin-to-obsidian 的下游链路（Whisper / 修正 / 保存），
只替换输入层（抖音链接解析 → 视频号 MITM 抓包 / 本地文件）。

用法：
  # 本地视频文件（推荐日常用）
  python wechat_to_obsidian.py --video "C:/videos/xxx.mp4"

  # 视频号链接（需要 mitmdump 抓包）
  python wechat_to_obsidian.py --link "https://channels.weixin.qq.com/..."

  # 指定标题（覆盖自动识别的）
  python wechat_to_obsidian.py --video "xxx.mp4" --title "我的标题"
"""

import sys
import re
import argparse
from pathlib import Path
from datetime import datetime

# ============================================================
# 路径设置：复用 douyin-to-obsidian 的模块
# ============================================================

SCRIPT_DIR = Path(__file__).parent
DOUYIN_DIR = SCRIPT_DIR.parent / "douyin-to-obsidian"

# 将 douyin-to-obsidian 加入搜索路径
if str(DOUYIN_DIR) not in sys.path:
    sys.path.insert(0, str(DOUYIN_DIR))

# ---- 复用 douyin-to-obsidian 的函数 ----

# 方式 1：直接从 douyin_to_obsidian 导入
try:
    from douyin_to_obsidian import (
        extract_audio,
        transcribe_with_whisper,
        correct_text,
        save_to_obsidian,
        setup_ffmpeg,
        cfg as douyin_cfg,
    )
    DOUYIN_IMPORT_OK = True
except ImportError as e:
    print(f"⚠️  无法从 douyin-to-obsidian 导入: {e}")
    print("    将使用内置 fallback 实现")
    DOUYIN_IMPORT_OK = False
    douyin_cfg = None

# ---- 导入视频号下载模块 ----
from wechat_downloader import get_video_info


# ============================================================
# 配置加载
# ============================================================

def load_config():
    """加载配置，优先用 wechat 自己的 config，fallback 用 douyin 的"""
    config_path = SCRIPT_DIR / "config.py"
    if config_path.exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location("wechat_config", str(config_path))
        cfg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cfg)
        return cfg
    if douyin_cfg:
        return douyin_cfg
    return None

cfg = load_config()

# 默认参数
OBSIDIAN_PATH = Path(getattr(cfg, "OBSIDIAN_PATH", None) or Path.home() / "ObsidianVault")
TEMP_PATH = Path(getattr(cfg, "TEMP_PATH", None) or SCRIPT_DIR / "temp")
WHISPER_MODEL = getattr(cfg, "WHISPER_MODEL", None) or "base"

for p in [OBSIDIAN_PATH, TEMP_PATH]:
    p.mkdir(parents=True, exist_ok=True)


# ============================================================
# 内置 fallback（当 douyin 导入失败时）
# ============================================================

_fallback_setup_done = False

def _setup_fallback():
    """设置内置 fallback 的依赖"""
    global _fallback_setup_done
    if _fallback_setup_done:
        return
    if not DOUYIN_IMPORT_OK:
        try:
            setup_ffmpeg()
        except NameError:
            pass
    _fallback_setup_done = True


def _fallback_extract_audio(video_path, audio_path=None):
    """内置音频提取 fallback"""
    from moviepy import VideoFileClip
    if audio_path is None:
        audio_path = Path(video_path).with_suffix(".mp3")
    print("正在提取音频...")
    video = VideoFileClip(str(video_path))
    audio = video.audio
    audio.write_audiofile(str(audio_path))
    video.close()
    print(f"音频提取完成: {audio_path}")
    return Path(audio_path)


def _fallback_transcribe(audio_path):
    """内置 Whisper 转录 fallback"""
    import whisper
    setup = DOUYIN_IMPORT_OK and setup_ffmpeg or (lambda: None)
    setup()
    print("正在加载 Whisper 模型...")
    model = whisper.load_model(WHISPER_MODEL)
    print("正在识别语音...")
    result = model.transcribe(str(audio_path), language="zh")
    text_len = len(result["text"])
    print(f"语音识别完成，共 {text_len} 字")
    return result["text"]


def _fallback_correct(text):
    """内置错字修正 fallback"""
    corrections = {
        "避允": "毕昇", "音乐局": "Claude", "音乐局儿": "Claude",
        "米游": "米哈游", "米友": "米哈游",
        "崩铁": "星穹铁道", "崩三": "崩坏3",
    }
    for wrong, correct in corrections.items():
        text = text.replace(wrong, correct)
    return text


# ============================================================
# 统一的函数包装器
# ============================================================

def _extract_audio(video_path, audio_path=None):
    if DOUYIN_IMPORT_OK:
        return extract_audio(video_path, audio_path)
    return _fallback_extract_audio(video_path, audio_path)


def _transcribe(audio_path):
    if DOUYIN_IMPORT_OK:
        return transcribe_with_whisper(audio_path)
    return _fallback_transcribe(audio_path)


def _correct(text):
    if DOUYIN_IMPORT_OK:
        return correct_text(text)
    return _fallback_correct(text)


def _save_note(video_id, title, transcript, video_url):
    """保存 Obsidian 笔记"""
    date_str = datetime.now().strftime("%Y-%m-%d")
    safe_title = re.sub(r'[\\/:*?"<>|]', "_", title)[:50]

    # 保存到 raw/ 目录（遵循 vault 规范）
    raw_dir = OBSIDIAN_PATH / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    note_path = raw_dir / f"{date_str}-{video_id}.md"

    # 标签
    tags = ["视频号", "视频笔记", str(datetime.now().year)]
    if video_url:
        source_line = f"source: {video_url}"
    else:
        source_line = "source: 本地视频"

    frontmatter = f"""---
title: "{safe_title}"
tags: [{", ".join(tags)}]
category: 视频笔记
{source_line}
created: {date_str}
---
"""

    body = f"""# {safe_title}

> 📹 视频号视频笔记 · 由 Whisper 语音识别生成

## 🎙️ 转录原文

{transcript}

## 📝 要点笔记

<!-- 看完视频后在此记录核心要点 -->

-

## 🔗 关联

-
"""

    with open(note_path, "w", encoding="utf-8") as f:
        f.write(frontmatter + body)

    print(f"📝 笔记已保存: {note_path}")
    return note_path


# ============================================================
# 主流程
# ============================================================

def process_wechat_video(
    share_link: str = None,
    video_path: str = None,
    title: str = None,
    keep_temp: bool = False,
    no_audio: bool = False,
    output_dir: str = None,
):
    """完整的视频号 → Obsidian 处理流程"""
    print("=" * 60)
    print("视频号视频 → Obsidian 笔记")
    print("=" * 60)

    # 步骤 1：获取视频
    print("\n【步骤 1】获取视频...")
    video_info = get_video_info(share_link=share_link, video_path=video_path)

    video_id = video_info.get("video_id", datetime.now().strftime("%Y%m%d%H%M%S"))
    vid_title = title or video_info.get("title", "未命名视频")
    source_url = share_link or ""
    author = video_info.get("author", "")

    print(f"  标题: {vid_title}")
    if author:
        print(f"  作者: {author}")
    print(f"  视频ID: {video_id}")

    # 确定视频文件路径
    if "video_path" in video_info:
        vp = Path(video_info["video_path"])
    elif "file_path" in video_info:
        vp = Path(video_info["file_path"])
    else:
        raise RuntimeError("视频信息中没有文件路径")

    transcript = ""
    if not no_audio:
        # 步骤 2：提取音频
        print("\n【步骤 2】提取音频...")
        audio_path = _extract_audio(vp)

        # 步骤 3：Whisper 识别
        print("\n【步骤 3】Whisper 语音识别...")
        raw_text = _transcribe(audio_path)

        # 步骤 4：错字修正
        print("\n【步骤 4】错字修正...")
        transcript = _correct(raw_text)
        print(f"  修正后文本共 {len(transcript)} 字")
    else:
        print("\n⚠️  跳过音频处理")

    # 步骤 5：保存 Obsidian 笔记
    print("\n【步骤 5】保存到 Obsidian...")
    if output_dir:
        global OBSIDIAN_PATH
        OBSIDIAN_PATH = Path(output_dir)

    note_path = _save_note(video_id, vid_title, transcript, source_url)

    # 清理
    if not keep_temp and not no_audio:
        print("\n【清理】删除临时文件...")
        for fp in [vp, audio_path if 'audio_path' in dir() else None]:
            if fp and Path(fp).exists():
                try:
                    Path(fp).unlink()
                    print(f"  已删除: {fp}")
                except Exception as e:
                    print(f"  警告: {e}")

    print("\n" + "=" * 60)
    print("✅ 处理完成！")
    print("=" * 60)
    print(f"\n📝 Obsidian 笔记: {note_path}")
    if vid_title:
        print(f"🔗 vault 内链接: [[{note_path.stem}|{vid_title}]]")

    return {
        "video_id": video_id,
        "title": vid_title,
        "author": author,
        "transcript": transcript,
        "note_path": note_path,
    }


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="视频号视频 → Obsidian 笔记",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  # 本地视频文件（最快）
  python wechat_to_obsidian.py --video "./my_video.mp4"

  # 视频号链接抓包
  python wechat_to_obsidian.py --link "https://channels.weixin.qq.com/..."

  # 指定标题
  python wechat_to_obsidian.py --video "xxx.mp4" --title "如何做好时间管理"

  # 跳过音频（仅保存视频信息骨架）
  python wechat_to_obsidian.py --video "xxx.mp4" --no-audio

  # 保留临时文件
  python wechat_to_obsidian.py --video "xxx.mp4" --keep-temp
        """
    )

    parser.add_argument("--link", "-l", help="视频号分享链接")
    parser.add_argument("--video", "-f", help="本地视频文件路径")
    parser.add_argument("--title", "-t", help="自定义标题（覆盖自动识别）")
    parser.add_argument("--keep-temp", "-k", action="store_true", help="保留临时文件")
    parser.add_argument("--no-audio", "-n", action="store_true", help="跳过音频处理")
    parser.add_argument("--output", "-o", help="Obsidian vault 路径（覆盖配置文件）")

    args = parser.parse_args()

    if not args.link and not args.video:
        parser.print_help()
        print("\n❌ 请提供 --link 或 --video 参数")
        sys.exit(1)

    try:
        process_wechat_video(
            share_link=args.link,
            video_path=args.video,
            title=args.title,
            keep_temp=args.keep_temp,
            no_audio=args.no_audio,
            output_dir=args.output,
        )
    except Exception as e:
        print(f"\n❌ 错误: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
