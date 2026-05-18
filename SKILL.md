---
name: "wechat-video-to-obsidian"
description: "视频号视频自动转Obsidian笔记。支持MITM抓包自动获取或本地视频文件，Whisper语音识别，自动修正错字，生成结构化Obsidian笔记。触发：'总结这个视频号'、'把视频号导入Obsidian'、'处理视频号视频'、发送视频号链接或本地视频路径。"
---

# 视频号视频转 Obsidian 笔记

将视频号视频自动转换为结构化的 Obsidian 笔记。

## 两种模式

### 本地模式（推荐日常用）
用户提供本地视频文件（微信保存/录屏），直接处理。

```
python wechat_to_obsidian.py --video "视频路径.mp4"
```

### 抓包模式（自动获取）
启动 MITM 代理拦截视频号流量，自动捕获视频。

前置条件：
- `pip install mitmproxy`
- 安装 mitmproxy CA 证书
- 配置系统代理 127.0.0.1:8080

```
python wechat_to_obsidian.py --link "视频号分享链接"
```

## 文件结构

```
wechat-video-to-obsidian/
├── SKILL.md                # 本文件
├── wechat_to_obsidian.py   # 主流程
├── wechat_downloader.py    # 下载模块（MITM 抓包 + 本地）
├── mitm_addon.py           # mitmdump 抓包 addon
├── config.py               # 配置文件
├── config.example.py       # 配置示例
└── README.md               # 详细文档
```

## 前置依赖

```bash
# 基础（复用 douyin-to-obsidian）
pip install requests openai-whisper moviepy imageio-ffmpeg

# 抓包模式额外
pip install mitmproxy
```

## 输出格式

笔记保存到 vault 的 `raw/` 目录，包含：
- Frontmatter（title, tags, category, source, created）
- Whisper 转录原文
- 笔记模板区
- 关联链接区

## 与 douyin-to-obsidian 的关系

复用了 douyin-to-obsidian 的下游链路（Whisper 识别、错字修正、Obsidian 保存），只替换了上游的视频获取方式。
