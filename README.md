[![EN](README_EN.md)](README_EN.md) ｜ [中文](README.md)

# 🎧 Bookmadebook — 把一本书变成一集能听的精读音频

> **纯音频**书籍精读生成 Skill（Hermes Agent / Claude Code / Codex 通用）
> 一句话 → 讲书稿 → 门禁 → TTS → 响度归一 → AI 声明 → 封面 + 章节，全链路命令行跑完

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://python.org)
[![Duration](https://img.shields.io/badge/duration-3%E2%80%93120%20min-green.svg)](#-时长自由选择)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

---

## 这是什么

不是一个"读书 App"，是一套**可编程的讲书音频生产线**：

- 你给书名 + 想要的时长（3 分钟到 2 小时，自由选）
- 它写 TED 风格的讲书稿（有钩子、有起伏、每 2.5 分钟一个具体信息）
- 过九项硬门禁（时长/钩子/密度/情绪/金句/禁词/AI 声明）
- edge-tts 渲染成片 → EBU R128 归一到 **−16 LUFS** → 写 22 字 AI 声明 → 打 AIGC 元数据 + 真实章节标记
- 输出：MP3 + 讲书稿 + 1400×1400 封面 + 标题简介 + 质检报告

全程无需人工剪辑，冷渲染 9 分钟音频约 2 分钟，45 分钟音频约 6.5 分钟。

---

## 🎧 试听

| 示例 | 风格 | 时长 | 说明 |
|------|------|------|------|
| [骆驼祥子 · 45 分钟完整版](https://github.com/QINGcha7911/bookmadebook/releases/download/v2.7.0/camel-xiangzi-45min.mp3) | TED 长表单集 | 44 min | 8 章结构，−16.4 LUFS，8 个真实章节标记 |
| [骆驼祥子 · 第 1 集](examples/骆驼祥子-9分钟.mp3) | TED 单集 | 9 min | 系列化默认档位 |
| [活着 · TED 演讲版](examples/活着-TED演讲版.mp3) | TED | 9 min | 情绪层 + 停顿 + 金句垫乐 |
| [小王子 · 儿童睡前版](examples/小王子-儿童睡前版.mp3) | 亲子 | 2.5 min | 慢速 + 内容过滤 |
| [思考快与慢 · 精读](examples/思考快与慢-精读.mp3) | 深度 | 2 min | 深度精读模式 |

> 全部示例均为**实际生成并交付**的成片，非演示素材。

---

## 📏 时长自由选择

用户说多长就做多长，门禁只卡 **3 分钟下限**（防半成品），**上不封顶**。

| 指定时长 | 口播汉字（3.7 字/秒） | 结构要求 |
|---|---|---|
| 3–8 min | 670–1,780 | 单一线索，1 个转折 |
| 9–16 min | 2,000–3,550 | 2 个转折 + 1 处高潮（系列默认） |
| 17–30 min | 3,770–6,660 | 3 个转折，3–4 章 |
| 31–45 min | 6,880–10,000 | 4 个转折，5–6 章，**2 处小高潮** |
| 46–90 min | 10,200–20,000 | 按有声书分「卷」，每 15 分钟可独立收听 |

信息密度窗会随时长自适应（≤20 min 用 90 s 窗，≤45 min 用 150 s，更长用 180 s），否则长篇必然被误判「空洞」。

---

## 📊 45 分钟长表单集实测（2026-11-30）

| 指标 | 读数 |
|---|---|
| 稿件 | 全文 11,259 汉字 / 口播 9,830 → 门禁 **FAIL 0 / WARN 0** |
| 成片 | 2,648.8 s = **44.13 min**，190 个表演块拼接，偏差 0% |
| 响度 | **−16.4 LUFS**，LRA 3.8 LU |
| 章节 | 8 个真实章节（开场 0.00 / 第一章 2.14 / … / 尾声 37.85 min） |
| 合规 | 开头零声明，结尾 43:59 起念 22 字 AI 声明，AIGC 元数据已写入 |
| 交付 | 40.4 MB（> 30 MB 走网盘/平台直传，不硬压码率） |

---

## ⚙️ 技术链路

```
讲书稿.md
   │
   ├─ audio_gate.py          九项硬门禁（时长/钩子/起伏/密度/金句/禁词/AI 声明/章节）
   │
   ├─ ted_director.py        表演块切分 + 情绪表 + smooth_blocks（语速相邻限幅 ±2%，
   │                         pitch 恒 +0Hz、volume 恒 +0% —— 变调=换人，禁止）
   │
   ├─ streaming_pipeline.py  edge-tts 逐块合成 → 拼接 → 章节标记 → 输出
   │                         （L1/L2/L3 三级缓存，断点续跑）
   │
   ├─ audio_loudnorm.py      EBU R128 两遍法 → −16 LUFS
   ├─ audio_ai_label.py      结尾 22 字声明 + AIGC 元数据
   ├─ fix_chapters.py        按 # 标题重写真实章节（不必重渲染）
   └─ make_audio_cover.py    Pillow 1400×1400 封面，零外部 API
```

### 九项硬门禁

| 项 | 标准 |
|---|---|
| 时长 | 口播汉字折算 ≥3 min（3–16 正常；>16 仅提示完播率，不拦） |
| 开场钩子 | 前 40 字禁「大家好／今天推荐／这本书叫」，第 0 秒即冲突 |
| 情绪起伏 | ≥10 处标注、≥4 种、单一情绪 ≤50%、高能≥2 且低能≥2 |
| 信息密度 | 自适应窗内「数字/引号对白/数量词」空窗率 ≤30% |
| 金句 | 按时长 4–14 条，独占一行 |
| 正文禁词 | 禁「本章／前面说过／正如刚才／接下来我们」 |
| 结尾钩子 | 末 120 字含「下一集」 |
| AI 标识 | 稿末 260 字内含 22 字声明 |
| 章节 | 2–8 个 `#` 标题 |

---

## 🚀 快速开始

```bash
git clone https://github.com/QINGcha7911/bookmadebook.git ~/.hermes/skills/productivity/bookmadebook
pip install edge-tts mutagen pillow faster-whisper
sudo apt install ffmpeg        # macOS: brew install ffmpeg
```

```bash
# 1) 过门禁
python3 scripts/audio_gate.py 讲书稿.md --book 骆驼祥子

# 2) 渲染（后台跑，别用前台超时）
python3 scripts/streaming_pipeline.py -f 讲书稿.md -o out.mp3 \
        --voice zh-CN-YunjianNeural --style ted --mode full

# 3) 响度归一 → 4) AI 声明打标 → 5) 章节校正 → 6) 封面
python3 scripts/audio_loudnorm.py out.mp3
python3 scripts/audio_ai_label.py out.mp3 --script 讲书稿.md --book 骆驼祥子
python3 scripts/fix_chapters.py 讲书稿.md out_labeled.mp3 [concat_list.txt]
python3 scripts/make_audio_cover.py cover.png "骆驼祥子" "老 舍" "副标题" "第二行" "9 分钟"
```

---

## ✅ 合规

- **AI 声明只在结尾 22 字**：「本集由 AI 生成，仅为观点引用，版权归原作者所有。」
- 开头零声明（开头 15 秒是完播率命门）
- ID3 写入 `AIGC=AI-generated` + `AIGC:label=explicit+implicit`，平台可读
- 封面同步小字「本集由 AI 生成，仅为观点引用」
- 付费专辑定位写「精读/解读」，不写「讲书」

---

## 🚧 边界

- **不做视频**：v2.2 的视频合成链（`video_composer.py` / `scene_*`）为历史能力，代码保留但不在主链、不维护
- **交付体积**：>30 分钟成片约 40 MB，飞书/微信传不了，走网盘或平台直传
- **TTS 依赖**：edge-tts 走微软公开端点，需稳定网络；被限流时换时段重试
- **不做盗版**：精读=观点引用与导读，书源为公版书 / 公开资料 / 用户自有正版

---

## 🗓️ 更新日志

| 日期 | 版本 | 内容 |
|---|---|---|
| 2026-11-30 | v2.7.0 | 🎧 **定位收敛为纯音频**：取消 16 分钟硬上限（3 min 起，上不封顶）；密度窗自适应；**修复音色不一致**（pitch/volume 归零，语速相邻限幅 ±2%，碎块合并）；**修复章节标记**（原实现一段一章，45 分钟稿写出 190 个假章节 → 现按 `#` 标题取真实偏移）；新增 `fix_chapters.py`；45 分钟长表单集实测通过 |
| 2026-09-27 | v2.6.0 | 流水线优化：VL 复核成本、池地域审计、QC 三件套 |
| 2026-08-16 | v2.2.1 | 性能修复：zoompan 冗余计算消除；DSH 独立审查驱动七项修复 |
| 2026-08-14 | v2.2.0 | 视频合成器正式版（历史能力，已不维护） |

---

## 📁 项目结构

```
bookmadebook/
├── SKILL.md                  # 主技能文件（定位/口径/工作流）
├── prompts/audio_ted_mode.txt # 纯音频写稿模板
├── scripts/
│   ├── audio_gate.py         # 九项硬门禁
│   ├── ted_director.py       # 表演块 + 情绪表 + 音色一致性
│   ├── streaming_pipeline.py # 合成/拼接/章节
│   ├── audio_loudnorm.py     # −16 LUFS 两轮归一
│   ├── audio_ai_label.py     # AI 声明 + AIGC 元数据
│   ├── fix_chapters.py       # 章节重写
│   ├── make_audio_cover.py   # 1400×1400 封面
│   ├── cache_manager.py      # L1/L2/L3 缓存
│   └── (视频链, 归档不维护) video_composer.py / scene_*.py
├── references/               # 口径与执行手册（14 篇）
└── examples/                 # 示例音频
```

---

## 🤝 贡献

- 🐛 [提 Issue](https://github.com/QINGcha7911/bookmadebook/issues/new?template=bug_report.yml)
- 💡 [提建议](https://github.com/QINGcha7911/bookmadebook/issues/new?template=feature_request.yml)

单人维护，Issue 由 AI Agent 团队（Hermes / Codex）分类与处理。

---

## 📄 License

[MIT](LICENSE) © 2026 QINGcha7911
