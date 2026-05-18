#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频号 MITM 抓包 addon — 给 mitmdump 加载使用

用法：
    mitmdump -s mitm_addon.py --set output_dir=./downloads

原理：
    微信播放视频号视频时，客户端会通过 HTTPS 请求视频数据。
    本 addon 作为 MITM 中间人拦截这些请求，提取视频 URL、标题、解密密钥。
"""

import json
import re
import os
import threading
from pathlib import Path
from datetime import datetime

# ============================================================
# 状态管理（跨请求共享，线程安全）
# ============================================================

class SharedState:
    """跨请求的共享状态"""
    def __init__(self):
        self.lock = threading.Lock()
        self.captures = []          # 抓到的视频列表
        self.output_dir = None      # 输出目录
        self.auto_download = False  # 是否自动下载

state = SharedState()


# ============================================================
# 目标 URL 模式 — 视频号相关的 API 端点
# ============================================================

FINDER_PATTERNS = [
    r"channels\.weixin\.qq\.com",       # 视频号主域名
    r"finder\.video\.qq\.com",           # 视频 CDN
    r"snsfront\.findervideo\.qq\.com",   # 新版本视频号 API
    r"finder\.assistant\.qq\.com",       # 助手 API
]

# 视频数据 API — 这些端点返回视频元信息
VIDEO_API_PATTERNS = [
    r"/finder/object/",          # 视频对象信息
    r"/finder/video/",           # 视频流信息
    r"/finder/feed/",            # Feed 流（含视频列表）
    r"finder_feed",              # Feed 流 v2
    r"getobjectdata",            # 获取对象数据
    r"videoplayback",            # 视频播放
]


def _match_url(url: str, patterns: list) -> bool:
    """检查 URL 是否匹配任一模式"""
    for p in patterns:
        if re.search(p, url, re.IGNORECASE):
            return True
    return False


def _is_finder_domain(url: str) -> bool:
    return _match_url(url, FINDER_PATTERNS)


def _is_video_api(url: str) -> bool:
    return _match_url(url, VIDEO_API_PATTERNS)


# ============================================================
# 视频信息提取
# ============================================================

def _try_parse_json(text: str) -> dict | None:
    """尝试从文本中解析 JSON"""
    if not text:
        return None
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        pass

    # 尝试从文本中提取 JSON 块
    for pattern in [r'\{.*"video".*\}', r'\{.*"feed".*\}', r'\{.*"object_desc".*\}']:
        m = re.search(pattern, text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group())
            except (json.JSONDecodeError, TypeError):
                continue
    return None


def _extract_video_from_json(data: dict) -> dict | None:
    """从 JSON 数据中提取视频信息"""
    result = {}

    # 多种可能的数据结构路径
    paths_to_try = [
        # 直接字段
        ("desc", "title"),
        ("object_desc", "description"),
        ("description", "title"),
        # 嵌套在 data 下
        ("data", "object_desc", "description"),
        ("data", "desc"),
        # feed 结构
        ("data", "feed", "desc"),
        ("feed", "desc"),
        # 对象结构
        ("object", "desc"),
        ("data", "object", "desc"),
        # 新版 API
        ("base_resp",),
        ("data", "base_resp"),
    ]

    for path in paths_to_try:
        obj = data
        for key in path:
            if isinstance(obj, dict) and key in obj:
                obj = obj[key]
            else:
                break
        else:
            if isinstance(obj, dict):
                # 提取标题
                for title_key in ["desc", "description", "title", "object_desc"]:
                    if title_key in obj:
                        result["title"] = str(obj[title_key])
                        break

                # 提取发布者
                if "nickname" in obj:
                    result["author"] = obj["nickname"]
                elif "finder_info" in obj and isinstance(obj["finder_info"], dict):
                    result["author"] = obj["finder_info"].get("nickname", "")

                # 提取视频 ID
                if "id" in obj:
                    result["video_id"] = str(obj["id"])
                elif "object_id" in obj:
                    result["video_id"] = str(obj["object_id"])
                elif "feed_id" in obj:
                    result["video_id"] = str(obj["feed_id"])

                if result:
                    break

    return result if result else None


def _extract_video_urls_from_json(data: dict) -> list[dict]:
    """从 JSON 中提取视频播放 URL 列表"""
    urls = []

    # 递归搜索 dict 中的 URL 字段
    def _search(obj, path=""):
        if isinstance(obj, dict):
            # 查找 video_url / url 字段
            for key in ["video_url", "url", "play_url", "spec_url", "hls_url"]:
                if key in obj and isinstance(obj[key], str):
                    val = obj[key]
                    if val.startswith("http"):
                        entry = {"url": val, "source_key": f"{path}.{key}"}

                        # 检查是否有解密密钥
                        if "decode_key" in obj:
                            entry["decode_key"] = obj["decode_key"]
                        if "seed" in obj:
                            entry["seed"] = obj["seed"]

                        # 分辨率信息
                        if "spec" in obj:
                            entry["spec"] = obj["spec"]

                        urls.append(entry)

            # 递归
            for k, v in obj.items():
                _search(v, f"{path}.{k}")

        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                _search(item, f"{path}[{i}]")

    _search(data)
    return urls


# ============================================================
# mitmproxy 钩子
# ============================================================

def load(l):
    """mitmproxy 加载时调用"""
    state.output_dir = l.options.get("output_dir", str(Path.home() / "wechat_videos"))
    state.auto_download = l.options.get("auto_download", False)
    Path(state.output_dir).mkdir(parents=True, exist_ok=True)


def response(flow):
    """拦截响应，提取视频信息"""
    url = flow.request.pretty_url

    # 只看视频号相关域名
    if not _is_finder_domain(url):
        return

    # 解析响应内容
    content = flow.response.text if flow.response else ""
    if not content:
        return

    data = _try_parse_json(content)
    if not data:
        return

    # 提取视频信息
    video_info = _extract_video_from_json(data)
    if not video_info:
        return

    # 提取视频 URL
    video_urls = _extract_video_urls_from_json(data)

    capture = {
        "timestamp": datetime.now().isoformat(),
        "api_url": url,
        "title": video_info.get("title", ""),
        "author": video_info.get("author", ""),
        "video_id": video_info.get("video_id", ""),
        "video_urls": video_urls,
    }

    with state.lock:
        state.captures.append(capture)

    # 打印到 mitmdump 控制台
    print(f"\n{'='*60}")
    print(f"🎬 捕捉到视频号视频!")
    print(f"   标题: {capture['title']}")
    print(f"   作者: {capture['author']}")
    print(f"   视频ID: {capture['video_id']}")
    if video_urls:
        print(f"   可用流: {len(video_urls)} 个")
        for u in video_urls:
            spec = u.get("spec", "unknown")
            has_key = "✅" if u.get("decode_key") else "❌"
            print(f"   - {spec} 解码密钥:{has_key}")
    print(f"{'='*60}\n")


# ============================================================
# 导出接口（供外部调用）
# ============================================================

def get_captures() -> list[dict]:
    """获取所有捕获的视频"""
    with state.lock:
        return list(state.captures)


def save_captures_json(output_path: str = None):
    """将捕获结果保存为 JSON"""
    if output_path is None:
        output_path = Path(state.output_dir) / "captures.json"

    with state.lock:
        data = {
            "capture_time": datetime.now().isoformat(),
            "count": len(state.captures),
            "videos": state.captures
        }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"📝 捕获结果已保存: {output_path}")
    return output_path
