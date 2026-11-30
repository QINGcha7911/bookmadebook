# Book-to-Audio 技术架构设计

## 概述

本书架将一本书转化为 5-30 分钟的精华解读音频。全链路：**书籍获取 → 内容抽取 → 智能摘要 → 脚本生成 → TTS 配音 → 音频后处理 → 分发输出**。

---

## 1. 系统架构总览

```
┌─────────────────────────────────────────────────────────┐
│                    用户输入「解读《XXX》」                   │
└────────────────────┬────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────┐
│   Layer 1: 书籍内容获取 (Content Acquisition)              │
│                                                         │
│   ┌──────────┐  ┌──────────┐  ┌──────────┐              │
│   │ WeRead   │  │ Anna's   │  │ Project  │  ← 多来源    │
│   │ 微信读书  │  │ Archive  │  │Gutenberg │    容错        │
│   └────┬─────┘  └────┬─────┘  └────┬─────┘              │
│        │              │             │                     │
│        ▼              ▼             ▼                     │
│   ┌─────────────────────────────────────┐                │
│   │ 格式统一层 (PDF/EPUB/MOBI/TXT → MD) │                │
│   └─────────────────────────────────────┘                │
└────────────────────────────────┬────────────────────────┘
                                 │ clean markdown
                                 ▼
┌─────────────────────────────────────────────────────────┐
│   Layer 2: 内容分析与脚本生成 (Content Pipeline)            │
│                                                         │
│   ┌─────────────────────────────────────┐                │
│   │ 章节拆分 + 字数统计 + 语言检测         │                │
│   └──────────────────┬──────────────────┘                │
│                      ▼                                   │
│   ┌─────────────────────────────────────┐                │
│   │ 深度选择器 (Speed/Standard/Deep)     │                │
│   └──────────────────┬──────────────────┘                │
│                      ▼                                   │
│   ┌─────────────────────────────────────┐                │
│   │ Prompt Engine (模板 + 上下文注入)     │                │
│   └──────────────────┬──────────────────┘                │
│                      ▼                                   │
│   ┌─────────────────────────────────────┐                │
│   │ LLM 生成解读脚本                       │                │
│   └─────────────────────────────────────┘                │
└────────────────────────────────┬────────────────────────┘
                                 │ script text
                                 ▼
┌─────────────────────────────────────────────────────────┐
│   Layer 3: TTS 引擎层 (Text-to-Speech)                    │
│                                                         │
│   ┌──────────┐  ┌──────────┐  ┌──────────┐              │
│   │ edge-tts │  │ OpenAI   │  │ Fish     │  ← 可插拔   │
│   │ (免费)   │  │ TTS      │  │ Speech   │    引擎      │
│   └────┬─────┘  └────┬─────┘  └────┬─────┘              │
│        │              │             │                     │
│        ▼              ▼             ▼                     │
│   ┌─────────────────────────────────────┐                │
│   │ 音频片段队列 (每段 ≤ 500 字符)       │                │
│   └─────────────────────────────────────┘                │
└────────────────────────────────┬────────────────────────┘
                                 │ raw audio segments
                                 ▼
┌─────────────────────────────────────────────────────────┐
│   Layer 4: 音频后处理 (Audio Post-Processing)              │
│                                                         │
│   ┌─────────────────────────────────────┐                │
│   │ 拼接 (pydub/ffmpeg concat)          │                │
│   ├─────────────────────────────────────┤                │
│   │ 变速 (tempo adjustment ±15%)        │                │
│   ├─────────────────────────────────────┤                │
│   │ 降噪 / 响度归一化 (loudnorm)          │                │
│   ├─────────────────────────────────────┤                │
│   │ 背景音乐叠加 (低音量 BGM)             │                │
│   └─────────────────────────────────────┘                │
└────────────────────────────────┬────────────────────────┘
                                 │ final MP3
                                 ▼
┌─────────────────────────────────────────────────────────┐
│   Layer 5: 分发输出 (Delivery)                             │
│                                                         │
│   飞书语音消息 / 本地文件 / Obsidian 笔记 + 音频链接        │
└─────────────────────────────────────────────────────────┘
```

---

## 2. Layer 1: 书籍内容获取 — 多来源容错策略

### 2.1 来源优先级与降级链

```
WeRead (微信读书 API) ───→ Anna's Archive ───→ Project Gutenberg ───→ URL直链下载
     │                          │                       │                       │
 有API Key                无API Key               公版书               用户提供链接
  优先使用                  自动降级                自动降级               手动输入
```

### 2.2 各来源详细方案

#### 来源 A: WeRead 微信读书（首选）

| 条件 | 动作 |
|------|------|
| `WEREAD_API_KEY` 已设置 | 调用 WeRead 的 `/book/bookInfo` 获取书籍元信息 |
| WeRead 有完整全文 | 通过 WeRead 的章节列表逐一拉取正文 |
| WeRead 只有试读 | 标记「仅试读」→ 降级到来源 B |

**实现要点：**
- 先调 `/store/search?keyword={书名}` 获取 bookId
- 再调 `/book/bookInfo?bookId={id}` 获取章节目录
- 逐章获取正文，合并为完整 Markdown
- WeRead 返回的纯文本无需格式转换，直接可用

#### 来源 B: Anna's Archive / Library Genesis（备选）

| 条件 | 动作 |
|------|------|
| 无 WeRead 或仅试读 | 调用 web_search 搜索 `"{书名}" + "annas-archive"` |
| 找到可下载链接 | 下载 EPUB/PDF → 格式转换 |
| 链接失效 | 搜索 `libgen.is` 备选 → 仍失败则降级到 C |

**格式转换命令（需安装 calibre 的 ebook-convert）：**
```bash
# EPUB → TXT
ebook-convert input.epub output.txt --txt-output-formatting=markdown

# PDF → TXT (需安装 poppler-utils)
pdftotext input.pdf output.txt

# 或使用 marker (ML-based PDF→MD，准确率更高)
marker_single input.pdf output.md
```

#### 来源 C: Project Gutenberg（公版书）

| 条件 | 动作 |
|------|------|
| 书籍为公版（通常 1928 年前出版） | 搜索 `gutenberg.org` 获取 txt 直链 |
| 非公版 | 返回错误「版权受限，请提供书籍文件或链接」 |

**查询方式：**
```bash
# Gutenberg 有结构化 API
curl -s "https://www.gutenberg.org/ebooks/search/?query={书名}&format=json"
```

#### 来源 D: 用户提供的 URL 或文件（手动兜底）

| 输入类型 | 处理方式 |
|----------|----------|
| URL（指向 EPUB/PDF/TXT） | `curl -L` 下载后转格式 |
| 文件路径（本地） | 读取后转格式 |
| 粘贴的文本 | 直接写为 markdown |

### 2.3 格式统一层

将各种输入格式统一为**纯 Markdown**，后续 pipeline 只处理 MD：

```
输入格式         转换工具                    输出
───────         ────────                   ────
WeRead API      JSON → str concat           Markdown
EPUB            ebook-convert → TXT+MD      Markdown
PDF (text)      pdftotext / marker          Markdown
PDF (scan)      OCR (pymupdf / tesseract)   Markdown
MOBI            ebook-convert / calibre     Markdown
TXT             直接读取                     Markdown
HTML            html2text / readability     Markdown
```

### 2.4 容错保障机制

```python
# 伪代码 — 容错调度逻辑
def acquire_book(book_name: str) -> str:
    sources = [
        ("weread", try_weread),
        ("annas_archive", try_annas_archive),
        ("gutenberg", try_gutenberg),
        ("user_provided", try_user_source),
    ]
    errors = []
    for name, fetcher in sources:
        try:
            markdown = fetcher(book_name)
            if markdown and len(markdown) > 500:  # 最低有效阈值
                return markdown
            errors.append(f"{name}: content too short ({len(markdown)} chars)")
        except Exception as e:
            errors.append(f"{name}: {e}")
            continue
    raise AcquireFailedError(f"All sources failed: {'; '.join(errors)}")
```

**关键决策：**
- 每来源超时 15 秒，总计获取阶段超时 60 秒
- 内容验证：至少 500 字符才算有效
- 若所有来源均失败，回退到要求用户提供文件/链接

---

## 3. Layer 2: 内容分析与脚本生成 — 提示词工程

### 3.1 深度等级体系

| 等级 | 名称 | 目标时长 | LLM成本 | 适宜场景 |
|------|------|----------|---------|---------|
| **speed** | 速览版 | 3-5 min | 低 (~1K tokens) | 碎片时间、通勤 |
| **standard** | 标准版 | 8-12 min | 中 (~4K tokens) | 默认选项 |
| **deep** | 精读版 | 15-30 min | 高 (~10K tokens) | 学习研究、深度内容 |

### 3.2 Prompt 模板体系

每个模板采用**三段式结构**：
1. **System Prompt** — 角色设定 + 输出规范
2. **Input Injection** — 书名字段 + 章节摘要 + 正文片段
3. **Format Spec** — 输出 JSON 结构定义

---

#### 模板 A: Speed Mode（速览版）

```
[SYSTEM]
你是一位书籍解读专家，将为一本书生成 3-5 分钟的速览版解读脚本。
输出为 JSON，严格按以下结构：

{
  "title": "《书名》速览版解读",
  "duration_seconds": 200,
  "segments": [
    {
      "role": "开场",
      "text": "一句话钩子 + 书名 + 作者 + 为什么这期值得听",
      "duration_estimate": 25
    },
    {
      "role": "核心观点",
      "text": "3 个最精炼的核心观点，每个 1-2 句话。不说案例，只说结论。",
      "duration_estimate": 120
    },
    {
      "role": "金句",
      "text": "1-2 句书中最有冲击力的原话。",
      "duration_estimate": 20
    },
    {
      "role": "总结",
      "text": "2-3 句话收束：这本书教会我们什么。",
      "duration_estimate": 35
    }
  ]
}

要求：
- 口语化，像朋友聊天
- 不出现「首先/其次/最后」等书面结构词
- 每句不超过 30 字
- 避免生僻概念，不解释术语
- 禁绝评价性开头如「这本书是一本...」

[BOOK METADATA]
书名: {book_name}
作者: {author}
字数: {word_count}
章节目录: {chapters}

[BOOK CONTENT]
以下为书籍精炼内容（LLM 预摘要后传入，约 1500 字）：
{condensed_content}
```

---

#### 模板 B: Standard Mode（标准版）

```
[SYSTEM]
你是一位书籍解读专家，将为《{book_name}》生成 8-12 分钟的深度解读脚本。
输出为 JSON，严格按以下结构：

{
  "title": "《书名》精华解读",
  "intro_quote": "一句最能概括全书精髓的原句作为引子",
  "duration_seconds": 600,
  "segments": [
    {
      "role": "开场 — 问题引入",
      "text": "从一个生活场景/痛点/矛盾问题切入，引出这本书要解决的核心问题。不要直接介绍书名。可用 2-3 个排比问句制造悬念。",
      "duration_estimate": 45
    },
    {
      "role": "作者与背景",
      "text": "用 2-3 句话介绍作者身份和写书背景，侧重「为什么是他写」。避免头衔堆砌。",
      "duration_estimate": 30
    },
    {
      "role": "核心观点 1",
      "text": "第一个核心观点：论点 + 1 个精炼案例/故事 + 实操启发",
      "duration_estimate": 100
    },
    {
      "role": "核心观点 2",
      "text": "第二个核心观点：同上结构",
      "duration_estimate": 100
    },
    {
      "role": "核心观点 3",
      "text": "第三个核心观点：同上结构",
      "duration_estimate": 100
    },
    {
      "role": "核心观点 4 (可选)",
      "text": "第四个观点，如果书中有值得补充的观点",
      "duration_estimate": 80
    },
    {
      "role": "金句回顾",
      "text": "2-3 句最精彩原句，自然串联，不加点评。",
      "duration_estimate": 25
    },
    {
      "role": "总结升华",
      "text": "用一句话总结全书核心信息。然后用 2-3 句话把观点延伸到更广的生活/工作场景。最后一句必须留下可行动的启发。",
      "duration_estimate": 40
    },
    {
      "role": "结尾导语",
      "text": "固定格式：「如果你觉得本期内容有帮助，欢迎分享给朋友。我们下期见。」",
      "duration_estimate": 10
    }
  ]
}

[STYLE RULES]
- 使用第二人称「你」，像在跟朋友聊天
- 每段开头用自然的连接语：「你有没有想过...」「打个比方...」「另一个让我印象深刻的是...」
- 禁止使用：首先、其次、总之、综上所述
- 案例要口语化：「有个程序员因为...」「我有个朋友就是...」
- 每个核心观点后紧跟「所以对我们来说...」
- 不用英文术语，不得已用时用括号标注中文释义

[BOOK CONTENT]
以下为书籍全文（约 5-10 万字）：
{full_text}
```

---

#### 模板 C: Deep Mode（精读版）

```
[SYSTEM]
你是一位图书研究员，将为《{book_name}》生成 15-30 分钟的精读版解读脚本。
输出为 JSON，严格按以下结构：

{
  "title": "《书名》精读拆解",
  "subtitle": "副标题，提炼全书核心命题",
  "duration_seconds": 1200,
  "segments": [
    {
      "role": "开场 — 为什么值得精读",
      "text": "用 3-5 句话说明这本书在领域内的地位、解决了什么根本问题、和同类书的差异。",
      "duration_estimate": 60
    },
    {
      "role": "作者研究背景",
      "text": "详细介绍作者的研究历程、写作动机、方法论来源。可以涉及其他学者/作品的对比。",
      "duration_estimate": 90
    },
    {
      "role": "全书框架总览",
      "text": "2 分钟快速总览全书结构和逻辑链条，让听众先建立地图再深入。",
      "duration_estimate": 120
    },
    {
      "role": "核心理论 1 — 深度剖析",
      "text": "第一个核心理论/概念：定义 → 原理 → 案例 → 实证数据 → 反驳常见误解。",
      "duration_estimate": 200
    },
    {
      "role": "核心理论 2 — 深度剖析",
      "text": "同上结构",
      "duration_estimate": 200
    },
    {
      "role": "核心理论 3 — 深度剖析",
      "text": "同上结构",
      "duration_estimate": 200
    },
    {
      "role": "核心理论 4 — 深度剖析",
      "text": "同上结构（如有）",
      "duration_estimate": 180
    },
    {
      "role": "理论交叉分析",
      "text": "将各核心理论联系起来，构建完整体系。指出理论之间的张力/互补关系。",
      "duration_estimate": 120
    },
    {
      "role": "现实应用",
      "text": "3 个具体场景的应用指南：工作中、生活中、思维中分别如何用。",
      "duration_estimate": 120
    },
    {
      "role": "延伸阅读建议",
      "text": "2-3 本相关书籍推荐，说明每本补充了什么视角。",
      "duration_estimate": 40
    },
    {
      "role": "总结与反思",
      "text": "用一段连贯叙述回顾全书，然后提出 1 个开放性问题留给听众思考。",
      "duration_estimate": 70
    },
    {
      "role": "结尾",
      "text": "固定格式尾语 + 下期预告。",
      "duration_estimate": 15
    }
  ]
}

[STYLE RULES]
- 允许使用专业术语，但必须在首次出现时用 2-3 秒解释
- 引用时需说明数据来源：「根据 2023 年 Nature 上的研究...」
- 可以分段引用原文，篇幅不超过全稿的 20%
- 每 2 分钟插入一个过渡：「好的，理解了这一点，我们来看另一个层面...」
- 结尾可以留悬念引导去读原书

[BOOK CONTENT]
以下为书籍全文（约 5-10 万字）：
{full_text}
```

### 3.3 预摘要策略（LLM Token 优化）

对于 5 万字以上的长书，直接全文注入 LLM 成本过高。采用**分步摘要法**：

```
Step 1: 章节级摘要
  ┌───────┐   ┌───────┐   ┌───────┐         每章 → LLM 总结为 200 字摘要
  │ Ch1   │   │ Ch2   │   │ Ch3   │         (并发处理，每章独立)
  │ 8000字│   │ 6000字│   │ 4500字│
  └───┬───┘   └───┬───┘   └───┬───┘
      │            │            │
      ▼            ▼            ▼
  ┌───────┐   ┌───────┐   ┌───────┐
  │200字  │   │200字  │   │200字  │
  └───────┘   └───────┘   └───────┘

Step 2: 分级注入
  =========================================
  Speed Mode:    只注入 step 1 的摘要串联
                   → ~1500 字
  Standard Mode: 注入 step 1 摘要 + 重点章节全文
                   → ~8000 字
  Deep Mode:     注入 step 1 摘要 + 50% 章节全文
                   → ~20000 字
  =========================================
```

**章节重要性评分**（用来决定哪些章节保留全文）：
- 字数超过平均字数 1.5 倍 → 重要章节（包含核心内容）
- 位于书籍前 30% → 保留全文（通常包含核心框架）
- 被其他来源（书评/笔记）高频引用 → 保留全文

---

## 4. Layer 3: TTS 引擎层 — 方案对比与选型

### 4.1 引擎横向对比

| 特性 | edge-tts | OpenAI TTS | Fish Speech | Azure TTS | ElevenLabs |
|------|----------|------------|-------------|-----------|------------|
| **价格** | **免费** | $15/1M chars | 免费(开源) | 按字符付费 | $5/月起 |
| **中文质量** | ★★★★ 优秀 | ★★★★★ 最佳 | ★★★ 良好 | ★★★★ 优秀 | ★★★★ 优秀 |
| **情感表现** | ★★★ 一般 | ★★★★★ 丰富 | ★★★ 一般 | ★★★★ 良好 | ★★★★★ 丰富 |
| **语速控制** | 原生 +-50% | 需 SSML | 需调整 | 原生 SSML | 原生 + slider |
| **长文本支持** | 不限(分片) | 4096 字符限制 | 不限 | 不限 | 5000 字符 |
| **延迟** | 快(边缘节点) | 中等 | 本地/快 | 较快 | 较慢 |
| **部署方式** | HTTP API | HTTP API | 本地/API | HTTP API | HTTP API |
| **多角色** | 切换 voice | 不支持 | 自定义 | 切换 voice | 切换 voice |

### 4.2 选型建议

```
                                 ┌──────────────────┐
                                 │  默认方案         │
                                 │  edge-tts (免费)  │
                                 └────────┬─────────┘
                                          │
                      ┌───────────────────┼───────────────────┐
                      │                   │                   │
                      ▼                   ▼                   ▼
              ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
              │ 质量升级      │   │ 多角色配音   │   │ 情感表达     │
              │ OpenAI TTS   │   │ Azure TTS    │   │ ElevenLabs   │
              │ (中文最佳)   │   │ (不同角色)   │   │ (文本+情感)  │
              └──────────────┘   └──────────────┘   └──────────────┘
```

**推荐策略（按场景）：**

| 场景 | 推荐引擎 | 说明 |
|------|----------|------|
| **快速测试/开发** | edge-tts | 零成本、零配置，pip 即用 |
| **生产部署（中文）** | edge-tts | 免费，中文语音丰富，质量可接受 |
| **高质量播客** | OpenAI TTS (tts-1-hd) | 情感最自然，但成本高（1小时 ≈ $1.5-$3） |
| **多角色对话** | Azure TTS | 支持 300+ 语音 + SSML 控制 |
| **情感驱动内容** | ElevenLabs | 文本+情感标签，表现力最强 |

### 4.3 edge-tts 详细配置

```bash
# 安装
pip install edge-tts

# 基础用法
edge-tts \
  --voice zh-CN-XiaoxiaoNeural \
  --text "你好，欢迎收听今天的书籍解读。" \
  --write-media output.mp3 \
  --write-subtitles output.srt

# 语速控制 (rate: +50% / -50%)
edge-tts \
  --voice zh-CN-XiaoxiaoNeural \
  --rate=+10% \
  --text "..." \
  --write-media output.mp3

# 音量 (volume: +20% / -20%)
edge-tts \
  --voice zh-CN-YunxiNeural \
  --volume=+10% \
  --text "..." \
  --write-media output.mp3
```

### 4.4 OpenAI TTS 配置

```python
# Python 示例
from openai import OpenAI
client = OpenAI()

response = client.audio.speech.create(
    model="tts-1-hd",       # 高质量模型
    voice="nova",            # 适合中文的女声
    input="解读文本内容...",
    speed=1.05,              # 略快于正常语速
)

# 流式写入（解决 4096 字符限制）
with open("output.mp3", "wb") as f:
    for chunk in response.iter_bytes():
        f.write(chunk)
```

### 4.5 TTS 引擎抽象接口

所有引擎统一实现以下接口，方便热切换：

```python
# tts_engine.py — 引擎抽象层
from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass
class TTSConfig:
    voice: str = "zh-CN-XiaoxiaoNeural"
    speed: float = 1.0      # 0.5 ~ 2.0
    volume: float = 1.0     # 0.0 ~ 2.0
    language: str = "zh-CN"

class TTSEngine(ABC):
    @abstractmethod
    def synthesize(self, text: str, config: TTSConfig) -> bytes:
        """将文本合成为 MP3 字节流"""
        pass

    @abstractmethod
    def batch_synthesize(self, segments: list[tuple[str, TTSConfig]]) -> list[bytes]:
        """批量合成多个片段（可并发）"""
        pass
```

---

## 5. Layer 4: 音频后处理

### 5.1 分段拼接

脚本生成的分段（开场/观点/金句/总结）被 TTS 独立生成后需要拼接。

```python
# 方案一：pydub（Python 原生，推荐）
from pydub import AudioSegment

def concatenate_audio(segments: list[bytes], gap_ms: int = 500) -> AudioSegment:
    result = AudioSegment.empty()
    for seg_bytes in segments:
        audio = AudioSegment.from_mp3(seg_bytes)
        result += audio
        result += AudioSegment.silent(duration=gap_ms)  # 段落间自然间隙
    return result

# 方案二：ffmpeg concat（适合超长输出）
# 1. 创建 file list
# 2. ffmpeg -f concat -safe 0 -i filelist.txt -c copy output.mp3
```

### 5.2 变速处理

```python
def adjust_tempo(audio: AudioSegment, ratio: float) -> AudioSegment:
    """
    变速（不改变音高）
    ratio: 0.8 = 慢20%, 1.2 = 快20%
    """
    # 使用 pydub 的 effects.speedup（基于 pydub >= 0.25）
    from pydub.effects import speedup
    if ratio == 1.0:
        return audio
    # speedup 接受 target_speed 或通过 play_speed 参数
    return speedup(audio, playback_speed=ratio)
```

**推荐变速范围：**
| 内容类型 | 推荐语速 | 说明 |
|----------|----------|------|
| 速览版 | 1.15x ~ 1.25x | 快节奏，信息密集 |
| 标准版 | 1.0x ~ 1.1x | 正常舒适区间 |
| 精读版 | 0.95x ~ 1.0x | 慢速有助于深度理解 |

### 5.3 响度归一化

```bash
# 使用 ffmpeg 的 loudnorm 滤镜（符合 EBU R128 标准）
ffmpeg -i input.mp3 -af loudnorm=I=-16:LRA=11:TP=-1.5 output.mp3
```

### 5.4 背景音乐叠加（可选）

```python
def add_background_music(
    voice: AudioSegment,
    music_path: str,
    music_volume: float = -25,  # dB，背景音比人声低 20-30dB
    fade_in: int = 3000,
    fade_out: int = 5000,
) -> AudioSegment:
    # 1. 加载背景音乐
    bgm = AudioSegment.from_file(music_path)

    # 2. 循环或裁剪到和语音等长
    if len(bgm) < len(voice):
        # 循环
        repeats = len(voice) // len(bgm) + 1
        bgm = bgm * repeats
    bgm = bgm[:len(voice)]

    # 3. 降低音量
    bgm = bgm + music_volume  # pydub 的 dB 衰减

    # 4. 淡入淡出
    bgm = bgm.fade_in(fade_in).fade_out(fade_out)

    # 5. 叠加
    return voice.overlay(bgm)
```

### 5.5 后处理 Pipeline 编排

```python
def post_process(segments_bytes: list[bytes], config: PostProcessConfig) -> bytes:
    # 1. 拼接
    audio = concatenate_audio(segments_bytes, gap_ms=config.gap_ms)

    # 2. 变速
    audio = adjust_tempo(audio, ratio=config.speed)

    # 3. 响度归一化
    # 导出为临时文件，ffmpeg 处理后再读回
    audio.export("_temp_raw.mp3", format="mp3")
    subprocess.run([
        "ffmpeg", "-y",
        "-i", "_temp_raw.mp3",
        "-af", f"loudnorm=I={config.loudness_target}:LRA=11:TP=-1.5",
        "_temp_normalized.mp3"
    ], check=True)
    audio = AudioSegment.from_mp3("_temp_normalized.mp3")

    # 4. 背景音乐（可选）
    if config.background_music:
        audio = add_background_music(audio, config.background_music_path)

    # 5. 导出最终文件
    audio.export(config.output_path, format="mp3", bitrate="192k")
    return config.output_path
```

---

## 6. Layer 5: 分发输出

### 6.1 输出形式

| 渠道 | 输出内容 | 实现方式 |
|------|----------|----------|
| **飞书** | MP3 语音消息 + 文稿链接 | `feishu_drive_add_comment` 或飞书 Bot 消息 API |
| **本地文件** | MP3 + markdown 文稿 | 写入 `~/book-to-audio/output/{书名}/` |
| **Obsidian** | 笔记文稿 + 音频内嵌链接 | Obsidian skill 写入 vault |
| **终端** | 播放 | `ffplay output.mp3` |

### 6.2 输出目录结构

```
~/book-to-audio/
└── {书名_作者}/
    ├── output.mp3              # 最终音频
    ├── script.md               # 完整解读文稿
    ├── config.json             # 本次运行配置
    ├── tts_segments/           # (保留) 各分段原始音频
    │   ├── 01_开场.mp3
    │   ├── 02_观点1.mp3
    │   └── ...
    └── book_content/           # (保留) 原始书籍内容
        ├── source.txt          # 来源信息
        ├── full_text.md        # 完整书籍文本
        └── chapter_summaries.md # 章节摘要
```

---

## 7. Hermes Skill 目录结构与配置

### 7.1 完整目录结构

```
~/.hermes/skills/productivity/book-to-audio/
│
├── SKILL.md                        # 技能主描述（已有）
│
├── references/
│   ├── tts-chinese-voices.md       # 中文语音参考（已有）
│   └── architectural-design.md     # 本技术架构文档
│
├── prompts/                        # 提示词模板
│   ├── speed_mode.txt              # 速览版 prompt
│   ├── standard_mode.txt           # 标准版 prompt
│   ├── deep_mode.txt               # 精读版 prompt
│   └── chapter_summary.txt         # 章节摘要 prompt
│
├── scripts/                        # 实现脚本
│   ├── acquire_book.py             # 书籍获取 + 格式统一
│   ├── summarize.py                # 内容摘要 pipeline
│   ├── generate_script.py          # LLM 脚本生成
│   ├── tts_engine.py               # TTS 引擎抽象 + 实现
│   ├── audio_postprocess.py        # 音频后处理
│   ├── delivery.py                 # 分发输出
│   └── main.py                     # 编排入口
│
├── templates/                      # 输出模板
│   ├── obsidian_note.md.j2         # Obsidian 笔记模板
│   └── script_doc.md.j2            # 文稿输出模板
│
└── config.yaml                     # 全局配置文件
```

### 7.2 配置文件设计

```yaml
# config.yaml — Book-to-Audio 全局配置
# 路径：~/.hermes/skills/productivity/book-to-audio/config.yaml

# === 书籍获取 ===
acquisition:
  timeout_seconds: 60
  min_content_length: 500
  sources_priority:
    - weread
    - annas_archive
    - gutenberg
    - user_provided
  weread:
    api_key_env: "WEREAD_API_KEY"  # 从环境变量读取
    endpoint: "https://i.weread.qq.com/api/agent/gateway"
  annas_archive:
    timeout: 15
  gutenberg:
    endpoint: "https://www.gutenberg.org/ebooks/search/"
  converter:
    calibre_path: "/usr/bin/ebook-convert"
    marker_path: "/usr/local/bin/marker_single"
    pdftotext_path: "/usr/bin/pdftotext"

# === 脚本生成 ===
script_generation:
  default_mode: "standard"    # speed | standard | deep
  llm:
    model: "deepseek"         # 使用当前 Hermes 配置的 LLM
    temperature: 0.6          # 脚本生成偏确定
    max_tokens: 4096
  chapter_summary:
    max_chapter_words: 200    # 每章摘要字数上限
  pre_summarize: true         # 长书预摘要

# === TTS ===
tts:
  default_engine: "edge-tts"  # edge-tts | openai | azure | azure-tts | elevenlabs | fish
  edge_tts:
    voice: "zh-CN-XiaoxiaoNeural"
    rate: "+10%"
    volume: "+0%"
    segment_max_chars: 500
    gap_between_segments_ms: 400
  openai:
    model: "tts-1-hd"
    voice: "nova"
    speed: 1.0
    api_key_env: "OPENAI_API_KEY"
  azure:
    region: "eastasia"
    api_key_env: "AZURE_TTS_KEY"
    voice: "zh-CN-XiaoxiaoNeural"
  elevenlabs:
    api_key_env: "ELEVENLABS_API_KEY"
    voice: "21m00Tcm4TlvDq8ikWAM"  # Rachel
    model: "eleven_monolingual_v1"

# === 音频后处理 ===
post_processing:
  speed:
    speed_mode: 1.2
    standard_mode: 1.0
    deep_mode: 0.95
  loudness:
    target: -16            # LUFS (EBU R128)
    lra: 11
    true_peak: -1.5
  background_music:
    enabled: false
    default_music: "~/.hermes/skills/productivity/book-to-audio/assets/bgm_soft.mp3"
    volume_db: -25
    fade_in_ms: 3000
    fade_out_ms: 5000

# === 输出 ===
delivery:
  default_channel: "local"  # local | obsidian | feishu
  output_dir: "~/book-to-audio"
  keep_intermediates: false # 是否保留分段音频和原文
  obsidian:
    vault_path_env: "OBSIDIAN_VAULT_PATH"
    notes_dir: "Book Notes"
  feishu:
    bot_token_env: "FEISHU_BOT_TOKEN"
```

### 7.3 Hermes 集成方式

该 Skill 通过 Hermes 工作流被调用，不独立运行服务。有两种集成模式：

**模式 A: 全自动（用户一句话触发）**
```
用户：「帮我解读《原子习惯》」
Hermes 流程：
  1. load skill book-to-audio
  2. read config.yaml → 获取配置
  3. run python scripts/acquire_book.py "原子习惯"
  4. run python scripts/summarize.py --mode standard
  5. run python scripts/generate_script.py --mode standard
  6. run python scripts/tts_engine.py
  7. run python scripts/audio_postprocess.py
  8. run python scripts/delivery.py
  9. 报告完成
```

**模式 B: 分步交互（用户逐步确认）**
```
用户：「帮我解读《原子习惯》」
Hermes：
  1. 先获取内容，显示章节目录让用户选择关注章节
  2. 选择深度（速览/标准/精读）
  3. 生成脚本预览，让用户编辑调整
  4. 确认后进行 TTS + 后处理
  5. 输出分发
```

---

## 8. 依赖清单

```bash
# 核心依赖
pip install edge-tts          # TTS 引擎
pip install pydub             # 音频处理
pip install openai            # OpenAI TTS (可选)
pip install requests          # HTTP 请求

# 格式转换（按需安装）
sudo apt-get install calibre             # ebook-convert (EPUB/MOBI→TXT)
sudo apt-get install poppler-utils       # pdftotext (PDF→TXT)
pip install marker-pdf                   # ML-based PDF→TXT (可选)
pip install pymupdf                      # PDF 处理
pip install readability-lxml             # HTML→Markdown

# 音频处理
sudo apt-get install ffmpeg              # 音频转码/后处理
```

---

## 9. 性能指标与限制

| 项目 | 指标 | 说明 |
|------|------|------|
| 文本获取 | ≤ 30s | 含来源尝试+降级 |
| 脚本生成 | ≤ 20s | 10万字书籍，含预摘要 |
| TTS 合成 | 约 2x 实时 | 10分钟音频 ≈ 5分钟合成 |
| 后处理 | ≤ 10s | 含拼接+归一化 |
| 总耗时 | ≤ 2min | 10分钟标准解读 |
| 最大书籍 | ≤ 30万字 | 超出需用户确认 |
| 音频质量 | 192kbps MP3 | CD 品质 |

---

## 10. 错误处理矩阵

| 阶段 | 错误类型 | 处理策略 |
|------|----------|----------|
| 书籍获取 | 所有来源不可用 | 提示用户手动提供文件/URL |
| 书籍获取 | WeRead 只有试读 | 自动降级到其他来源 |
| 书籍获取 | 下载的文件损坏 | 重新下载或切换来源 |
| 书籍获取 | 格式转换失败 | 提示用户提供 TXT 格式 |
| 脚本生成 | LLM 返回非 JSON | 重试最多 3 次，极端值下降级到命令行交互 |
| TTS | API 限流 | 等 5s 重试，最多 3 次 |
| TTS | 分段过长 | 自动截断至引擎限制 |
| 后处理 | pydub 缺失 | 回退到纯 ffmpeg 拼接 |
| 后处理 | 变速后音质下降 | 使用更高品质变速算法 (rubberband) |
