# wechat-video-to-obsidian

视频号视频 → Whisper 语音识别 → Obsidian 结构化笔记

## 和 douyin-to-obsidian 的关系

共享同一套下游链路（Whisper / 错字修正 / Obsidian 保存），只替换了输入层。

| | douyin-to-obsidian | wechat-video-to-obsidian |
|---|---|---|
| 视频获取 | 解析抖音 HTML `_ROUTER_DATA` | MITM 抓包 或 本地文件 |
| 音频提取 | moviepy | 复用 |
| 语音识别 | openai-whisper | 复用 |
| 错字修正 | text_corrections.json | 复用 |
| Obsidian 保存 | vault 根目录 | `raw/` 目录 |

## 两种使用模式

### 模式 A：本地视频文件（推荐日常用）

```bash
# 微信保存视频到本地 → 拖入处理
python wechat_to_obsidian.py --video "C:/Videos/wechat_video.mp4"

# 指定标题
python wechat_to_obsidian.py --video "xxx.mp4" --title "如何做好时间管理"
```

### 模式 B：MITM 抓包模式（自动获取）

```bash
# 步骤1：启动抓包
python wechat_to_obsidian.py --link "https://channels.weixin.qq.com/..."

# 启动后会自动打开 mitmdump 代理
# 步骤2：配置系统代理 → 127.0.0.1:8080
# 步骤3：打开微信 → 视频号 → 播放目标视频
# 步骤4：自动捕获 → 下载 → 识别 → 保存
```

### 命令行参数

| 参数 | 说明 |
|------|------|
| `--video`, `-f` | 本地视频文件路径 |
| `--link`, `-l` | 视频号分享链接 |
| `--title`, `-t` | 自定义标题 |
| `--keep-temp`, `-k` | 保留临时文件 |
| `--no-audio`, `-n` | 跳过音频（仅保存骨架） |
| `--output`, `-o` | Obsidian vault 路径 |

## 安装

```bash
# 基础依赖（复用 douyin-to-obsidian 的）
pip install requests openai-whisper moviepy imageio-ffmpeg

# MITM 抓包模式额外需要
pip install mitmproxy
```

### 配置 MITM 证书（首次使用抓包模式）

1. 启动一次 mitmdump：`mitmdump -p 8080`
2. 浏览器打开 `http://mitm.it`
3. 下载对应系统的证书并安装
4. Windows：安装到「受信任的根证书颁发机构」

## 输出格式

生成的 Obsidian 笔记保存在 `raw/` 目录：

```markdown
---
title: "视频标题"
tags: [视频号, 视频笔记, 2026]
category: 视频笔记
source: https://channels.weixin.qq.com/...
created: 2026-05-18
---

# 视频标题

> 📹 视频号视频笔记 · 由 Whisper 语音识别生成

## 🎙️ 转录原文

（Whisper 转录全文，已自动修正）

## 📝 要点笔记

-
```

## 故障排除

| 问题 | 方案 |
|------|------|
| 抓不到视频 | 检查系统代理、CA 证书、mitmdump 是否在运行 |
| 下载的视频无法播放 | 可能需要 XOR 解密（decode_key），当前版本暂未完全实现 |
| Whisper 失败 | `python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"` |

## License

MIT
