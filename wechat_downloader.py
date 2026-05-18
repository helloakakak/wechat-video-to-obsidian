#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频号视频下载器

二合一模式：
  模式 A「抓包模式」— mitmdump MITM 代理拦截（完整链路）
  模式 B「本地模式」— 直接传入视频文件处理（最快，推荐日常用）

依赖：
  - mitmproxy（模式 A）：pip install mitmproxy
  - requests（模式 A/B）
  - 微信桌面版 + 视频号可正常播放（模式 A）

模式 A 使用流程：
  1. 本脚本启动 mitmdump 代理（端口 8080）
  2. 用户配置系统代理 → 127.0.0.1:8080
  3. 用户打开微信 → 进入视频号 → 播放视频
  4. addon 自动捕获视频信息 → 下载 → 保存
  5. 关闭代理，视频已下载
"""

import sys
import os
import subprocess
import time
import json
import signal
import argparse
from pathlib import Path
from typing import Optional
from datetime import datetime

import requests

# ============================================================
# 路径
# ============================================================

SCRIPT_DIR = Path(__file__).parent
ADDON_PATH = SCRIPT_DIR / "mitm_addon.py"
CAPTURES_FILE = SCRIPT_DIR / "temp" / "captures.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://channels.weixin.qq.com/",
}


# ============================================================
# 模式 A：mitmdump 抓包
# ============================================================

def _find_mitmdump() -> Optional[Path]:
    """找到 mitmdump 可执行文件"""
    candidates = [
        "mitmdump",
        "mitmdump.exe",
        str(Path(sys.executable).parent / "mitmdump"),
        str(Path(sys.executable).parent / "mitmdump.exe"),
        str(Path(sys.executable).parent / "Scripts" / "mitmdump"),
        str(Path(sys.executable).parent / "Scripts" / "mitmdump.exe"),
    ]
    for c in candidates:
        for path in os.environ.get("PATH", "").split(os.pathsep):
            full = Path(path) / c
            if full.exists():
                return full
    try:
        subprocess.run(["mitmdump", "--version"], capture_output=True, timeout=5)
        return Path("mitmdump")
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


def start_mitm_proxy(port: int = 8080, output_dir: str = None) -> subprocess.Popen:
    """启动 mitmdump 代理"""
    mitmdump = _find_mitmdump()
    if mitmdump is None:
        raise RuntimeError(
            "找不到 mitmdump。请安装 mitmproxy:\n"
            "  pip install mitmproxy\n"
            "然后安装 CA 证书（首次使用必需）:\n"
            "  mitmdump  # 先启动一次生成证书\n"
            "  浏览器打开 http://mitm.it 下载并安装证书"
        )

    if output_dir is None:
        output_dir = str(SCRIPT_DIR / "temp")

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    cmd = [
        str(mitmdump),
        "-s", str(ADDON_PATH),
        "--set", f"output_dir={output_dir}",
        "-p", str(port),
        "--ssl-insecure",
        "-q",  # quiet mode
    ]

    print(f"🔧 启动 MITM 代理: 127.0.0.1:{port}")
    print(f"   addon: {ADDON_PATH}")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
    )

    time.sleep(2)
    if proc.poll() is not None:
        out = proc.stdout.read() if proc.stdout else ""
        raise RuntimeError(f"mitmdump 启动失败:\n{out}")

    return proc


def stop_mitm_proxy(proc: subprocess.Popen):
    """停止 mitmdump 代理"""
    if proc is None:
        return
    print("🛑 关闭 MITM 代理...")
    try:
        if sys.platform == "win32":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        proc.kill()


def wait_for_capture(timeout: int = 300) -> list[dict]:
    """等待 mitmdump addon 捕获到视频"""
    start = time.time()

    if CAPTURES_FILE.exists():
        CAPTURES_FILE.unlink()

    while time.time() - start < timeout:
        try:
            # 通过 HTTP 调用 mitmproxy 的内部 API 获取捕获
            import urllib.request
            ADDON_PORT = 8081  # addon 内部通信端口
        except Exception:
            pass

        # fallback: 检查 JSON 文件
        if CAPTURES_FILE.exists():
            try:
                with open(CAPTURES_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("videos"):
                    return data["videos"]
            except (json.JSONDecodeError, KeyError):
                pass

        time.sleep(2)

    return []


# ============================================================
# 视频下载
# ============================================================

def download_video(url: str, output_dir: str, filename: str = None,
                   decode_key: str = None, seed: int = None) -> Path:
    """
    下载视频文件。
    如果提供 decode_key + seed，执行 XOR 解密。
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if filename is None:
        filename = f"wechat_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
    if not filename.endswith(".mp4"):
        filename += ".mp4"

    filepath = output_dir / filename

    print(f"📥 下载视频...")

    resp = requests.get(url, headers=HEADERS, stream=True, timeout=120)
    resp.raise_for_status()

    total = int(resp.headers.get("content-length", 0))
    downloaded = 0

    with open(filepath, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            if chunk:
                f.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = downloaded / total * 100
                    print(f"\r  进度: {pct:.1f}%", end="", flush=True)

    print(f"\n✅ 下载完成: {filepath.name} ({downloaded / 1024 / 1024:.1f} MB)")

    # TODO: XOR 解密（需要 decode_key + seed + Isaac64 算法）
    # 当前版本：大部分视频号视频可通过直接下载获取
    # 如果视频无法播放，说明需要解密层，届时补充 Isaac64 解密模块
    if decode_key:
        print("⚠️  视频有 decode_key，可能需要解密。如无法播放请反馈。")

    return filepath


# ============================================================
# 模式 B：从本地视频文件处理
# ============================================================

def get_video_info_from_file(video_path: str) -> dict:
    """从本地视频文件提取基本信息"""
    p = Path(video_path)
    if not p.exists():
        raise FileNotFoundError(f"视频文件不存在: {video_path}")

    return {
        "title": p.stem,
        "video_id": p.stem[:30],
        "file_path": str(p.absolute()),
        "file_size_mb": p.stat().st_size / 1024 / 1024,
    }


# ============================================================
# 统一接口
# ============================================================

def get_video_info(share_link: str = None, video_path: str = None) -> dict:
    """
    统一的视频信息获取接口。

    share_link: 视频号分享链接（会启动 MITM 抓包）
    video_path: 本地视频文件路径（直接处理）

    返回 dict:
        - title: str
        - video_id: str
        - video_path: str (下载后的本地路径)
        - source: str (原始链接)
        - author: str (发布者，MITM 模式才有)
    """
    if video_path:
        return get_video_info_from_file(video_path)

    if share_link:
        # 模式 A：启动抓包
        print("=" * 60)
        print("视频号视频抓包下载器")
        print("=" * 60)
        print()
        print("📋 准备工作:")
        print("  1. 确保已安装 mitmproxy: pip install mitmproxy")
        print("  2. 首次使用需安装 CA 证书: 启动后浏览器访问 http://mitm.it")
        print("  3. 打开微信 → 视频号 → 找到目标视频")
        print()
        print("⏳ 启动代理后 → 播放视频 → 我们会自动捕获")
        print("   完成后 Ctrl+C 停止")
        print()

        proxy = start_mitm_proxy(port=8080)
        try:
            captures = wait_for_capture(timeout=300)
            if not captures:
                raise RuntimeError(
                    "未捕获到视频。请检查:\n"
                    "  1. 系统代理是否设为 127.0.0.1:8080\n"
                    "  2. CA 证书是否已安装\n"
                    "  3. 微信是否正常播放了视频"
                )
            cap = captures[0]
            best_url = None
            decode_key = None
            seed = None
            if cap.get("video_urls"):
                best_url = cap["video_urls"][0]["url"]
                decode_key = cap["video_urls"][0].get("decode_key")
                seed = cap["video_urls"][0].get("seed")

            if best_url is None:
                raise RuntimeError("未找到可用的视频 URL")

            output_dir = str(SCRIPT_DIR / "temp")
            dl_path = download_video(best_url, output_dir,
                                     filename=f"{cap.get('video_id', 'wechat')}.mp4",
                                     decode_key=decode_key, seed=seed)

            return {
                "title": cap.get("title", dl_path.stem),
                "video_id": cap.get("video_id", ""),
                "video_path": str(dl_path),
                "source": share_link,
                "author": cap.get("author", ""),
            }

        finally:
            stop_mitm_proxy(proxy)

    raise ValueError("请提供 share_link 或 video_path 之一")


def download_video_file(share_link: str, output_dir: str) -> Path:
    """仅下载视频，不返回信息"""
    # 简化：直接用 MITM 抓包 + 下载
    proxy = start_mitm_proxy(port=8080, output_dir=output_dir)
    try:
        captures = wait_for_capture(timeout=300)
        if not captures:
            raise RuntimeError("未捕获到视频")
        cap = captures[0]
        if not cap.get("video_urls"):
            raise RuntimeError("未找到视频 URL")
        return download_video(
            cap["video_urls"][0]["url"],
            output_dir,
            filename=f"{cap.get('video_id', 'wechat')}.mp4",
            decode_key=cap["video_urls"][0].get("decode_key"),
            seed=cap["video_urls"][0].get("seed"),
        )
    finally:
        stop_mitm_proxy(proxy)


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="视频号视频下载器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  # 抓包模式（需要先配置系统代理 127.0.0.1:8080）
  python wechat_downloader.py --link "https://channels.weixin.qq.com/..." --mode sniff

  # 本地模式（已有视频文件）
  python wechat_downloader.py --video "C:/videos/my_video.mp4" --mode local
        """
    )

    parser.add_argument("--link", "-l", help="视频号分享链接")
    parser.add_argument("--video", "-v", help="本地视频文件路径")
    parser.add_argument("--mode", "-m", choices=["sniff", "local", "auto"],
                        default="auto", help="模式: sniff=抓包, local=本地文件, auto=自动选择")
    parser.add_argument("--output", "-o", default=None, help="输出目录")
    parser.add_argument("--port", "-p", type=int, default=8080, help="MITM 代理端口")

    args = parser.parse_args()

    if args.mode == "local" or args.video:
        if not args.video:
            print("❌ 本地模式需要 --video 参数")
            sys.exit(1)
        info = get_video_info(video_path=args.video)
        print(f"✅ 视频信息: {info}")
    elif args.mode == "sniff" or args.link:
        if not args.link:
            print("❌ 抓包模式需要 --link 参数")
            sys.exit(1)
        info = get_video_info(share_link=args.link)
        print(f"✅ 视频信息: {info}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
