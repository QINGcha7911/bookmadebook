# book-to-audio 产品功能设计文档 v2.0

> **版本**: 2.0
> **更新**: 2026-07-30
> **角色**: 产品功能设计说明书（面向用户视角）

---

## 目录

1. [用户调用方式](#1-用户调用方式)
2. [时长控制算法](#2-时长控制算法)
3. [声音与语速配置](#3-声音与语速配置)
4. [精读深度分级](#4-精读深度分级)
5. [用户配置体系](#5-用户配置体系)
6. [交互流程概览](#6-交互流程概览)

---

## 1. 用户调用方式

### 1.1 一句话调用（默认模式）

用户只需一句自然语言，系统自动填充所有参数默认值：

```
帮我解读《原子习惯》
帮我解读《人类简史》
帮我解读《思考，快与慢》
```

→ 自动使用：深度 `standard` / 时长 ~8分钟 / 语音 `Xiaoxiao` / 语速 `normal`

### 1.2 带参数调用（进阶模式）

用户通过自然语言附加参数，覆盖默认配置：

```
帮我解读《原子习惯》，5分钟快速版
帮我深度解读《穷查理宝典》，15分钟，用男声沉稳风格
帮我解读《非暴力沟通》，女声，语速慢一点，10分钟完整版
帮我梗概一下《刻意练习》，3分钟
```

### 1.3 结构化参数调用（精确模式）

用户使用明确参数标签：

```
book-to-audio:
  book: 《创新者的窘境》
  depth: deep
  voice: Yunxi
  speed: slow
  duration_min: 12
```

或通过 Hermes 配置界面预设后，仍然使用一句话调用。

### 1.4 参数映射表

| 自然语言关键词 | 映射参数 | 示例 |
|---|---|---|
| "5分钟" / "快速" / "梗概" | depth=quick, duration=3~5 | "5分钟快速版" |
| "8分钟" / "标准" | depth=standard, duration=7~9 | "标准版即可" |
| "深度" / "完整" / "详细" | depth=deep, duration=12~20 | "深度解读" |
| "男声" / "沉稳" | voice=Yunxi | "用男声" |
| "女声" / "温柔" | voice=Xiaoxiao | "女声温柔点" |
| "慢速" / "慢一点" | speed=slow | "语速放慢" |
| "快一点" / "语速快" | speed=fast | "快节奏讲解" |

---

## 2. 时长控制算法

### 2.1 核心基准

| 参数 | 值 |
|---|---|
| **基准语速** | 100 汉字/分钟（标准语速，含停顿和篇章间隔） |
| **实际朗读速度** | 180~220 汉字/分钟（纯文本朗读） |
| **调整系数** | 停顿、语气转换、段落间隔约占总时长的 **40%~50%** |

### 2.2 不同深度的期望时长与字数

| 深度分级 | 目标时长 | 总字数范围 | 实际朗读字数 | 脚本结构 |
|---|---|---|---|---|
| `quick`（梗概） | 3~5 min | 300~500 字 | ≈700~1100 字 | 只含核心结论 + 1个案例 |
| `standard`（标准） | 7~10 min | 700~1000 字 | ≈1600~2200 字 | 开场 + 3~4核心观点 + 1金句 + 总结 |
| `deep`（深度） | 12~20 min | 1200~2000 字 | ≈2600~4400 字 | 开场 + 5~7核心观点 + 论据链 + 2~3金句 + 对比分析 + 总结 + 行动建议 |
| `full`（全书精讲） | 20~30 min | 2000~3000 字 | ≈4400~6600 字 | 章节逐层拆解 + 多视角分析 + 扩展阅读链接 |

### 2.3 字数 → 时长计算公式

```
预计时长(min) = (脚本总字数 × 1.8) / 220 × speed_adjustment

其中：
- 1.8 = 文本→朗读字数膨胀系数（含停顿、节奏间隔）
- 220 = 纯朗读速度（字/min）
- speed_adjustment:
  - slow   = 1.25（降速25%）
  - normal = 1.0
  - fast   = 0.85（提速15%）
```

**示例**：标准深度脚本 800 字，normal 语速
```
(800 × 1.8) / 220 × 1.0 = 6.5 min
```
加上开场/结尾音乐留白 ≈ 7~8 min，符合预期。

### 2.4 用户显式指定时长时的自适应算法

当用户要求"10分钟"但未指定深度时：

```
1. 确定目标时长 T（如 10 min）
2. 计算可用字数 = (T × 220) / 1.8 ≈ 1220 字
3. 匹配最佳深度：
   - T ≤ 5    → quick
   - 5 < T ≤ 10 → standard（微调素材量）
   - 10 < T ≤ 20 → deep（微调素材量）
   - T > 20   → full
4. 按匹配深度生成脚本，控制最终时长在 T ± 1 min
```

---

## 3. 声音与语速配置

### 3.1 内置语音配置

| ID | 语音 | 性别 | 风格标签 | 适合场景 | 默认选中 |
|---|---|---|---|---|---|
| `xiaoxiao` | zh-CN-XiaoxiaoNeural | 女 | 温柔、亲切、知性 | 知识分享、个人成长、心理 | ✅ |
| `yunxi` | zh-CN-YunxiNeural | 男 | 沉稳、专业、可信 | 商业、投资、历史、传记 | |
| `yunjian` | zh-CN-YunjianNeural | 男 | 活力、年轻、热情 | 科技、自我提升、轻快内容 | |
| `xiaoyi` | zh-CN-XiaoyiNeural | 女 | 成熟、典雅、文学感 | 文学、哲学、深度内容 | |
| `yunyang` | zh-CN-YunyangNeural | 男 | 新闻、大气、正式 | 严肃话题、专业报告 | |

### 3.2 语速级别

| 级别 | 值 | edge-tts 参数 | 等效字/分钟 | 适用场景 |
|---|---|---|---|---|
| `slow` | 慢速 | `rate=-15%` | 187 | 深度内容、哲学、用户要求放慢 |
| `normal` | 标准 | `rate=+0%` | 220 | 默认，绝大多数字幕 |
| `fast` | 快速 | `rate=+15%` | 253 | 梗概、熟悉领域、用户要求加快 |

### 3.3 用户自定义语音提示

用户在调用时可通过自然语言微调声音：

| 用户说法 | 解析结果 |
|---|---|
| "用 Xiaoxiao 的声音" | voice=xiaoxiao |
| "男声，沉稳一点" | voice=yunxi |
| "语速不要太快，慢慢讲" | speed=slow |
| "干练一点，语速快" | speed=fast |
| "像直播带货那种感觉" | voice=yunjian, speed=fast |
| "深夜电台那种感觉" | voice=xiaoxiao, speed=slow |

### 3.4 技术实现选型

| 方案 | 推荐度 | 原因 |
|---|---|---|
| **edge-tts**（本地调用） | ⭐⭐⭐⭐⭐ | 免费、支持中文多语音、rate 参数可控、无需 API Key |
| **OpenAI TTS** | ⭐⭐⭐ | 音质优秀但需 API 费用，中文语音少 |
| **ElevenLabs TTS** | ⭐⭐⭐ | 音质极佳但费用高，中文语音可选 |
| **火山引擎 TTS** | ⭐⭐⭐⭐ | 中文效果优，需注册+API，有免费额度 |

**默认方案**: edge-tts（零成本，高质量中文语音）

---

## 4. 精读深度分级

### 4.1 四级深度体系

#### Level 1: `quick`（梗概速览）

```
目标：3~5 分钟掌握核心结论
适合人群：通勤听、快速筛选、决策参考
素材结构：
  □ 一句话总结（本书核心在讲什么）
  □ 2~3 个最核心的观点（每个 50~80 字）
  □ 1 个代表性案例（≈100 字）
  □ 一句话行动建议
产出字数：300~500 字
音频时长：3~5 分钟
```

#### Level 2: `standard`（标准解读）[默认]

```
目标：7~10 分钟完整理解全书精华
适合人群：日常学习、知识输入
素材结构：
  □ 开场引入（本书背景、作者、为何值得读）≈100 字
  □ 3~4 个核心观点，每个附带简短论据 ≈150 字/个
  □ 1 句书中最打动人的金句 + 解读 ≈80 字
  □ 总结 + 个人感悟 + 行动建议 ≈120 字
产出字数：700~1000 字
音频时长：7~10 分钟
```

#### Level 3: `deep`（深度解读）

```
目标：12~20 分钟系统拆解全书框架
适合人群：想认真学一本书、学术/专业场景
素材结构：
  □ 开场：作者背景 + 全书定位 + 为什么这本书重要 ≈200 字
  □ 5~7 个核心观点，每个附带论据链 + 反面思考 ≈200 字/个
  □ 2~3 句金句 + 上下文解读 ≈150 字
  □ 与其他同类书籍的对比分析 ≈200 字
  □ 批判性思考：哪里不够好？有什么局限？≈150 字
  □ 总结 + 可执行的行动清单 ≈200 字
产出字数：1200~2000 字
音频时长：12~20 分钟
```

#### Level 4: `full`（全书精讲）

```
目标：20~30 分钟逐章精讲，几乎听完等于读了全书
适合人群：没时间精读但需要全面理解、备考、教学
素材结构：
  □ 引言：全书脉络总览 ≈200 字
  □ 每章/每大部分逐层拆解（3~5 个部分）≈400~600 字/部分
  □ 多视角评论（支持/反对/延伸）≈300 字
  □ 全书精华总结 ≈200 字
  □ 扩展阅读 + 关联知识体系 ≈150 字
产出字数：2000~3000 字
音频时长：20~30 分钟
```

### 4.2 深度选择指南（面向用户）

```
你希望：

□ 5分钟了解一下        → quick
□ 通勤听完就好          → standard  ← 默认
□ 想好好学这本书        → deep
□ 当音频课来听          → full

或者直接说具体的分钟数，系统自动匹配。
```

---

## 5. 用户配置体系

### 5.1 SKILL.md 配置格式（用户可编辑）

用户可在 SKILL.md 的 `settings` 节中配置个人偏好：

```yaml
# ~/.hermes/skills/productivity/book-to-audio/SKILL.md
---
name: book-to-audio
description: 书籍解读音频生成 — 选书→精读→脚本→语音→输出，全自动
platforms: [linux, macos, windows]

# ═══════════════════════════════════════
# 用户配置区 — 修改以下配置影响所有解读
# ═══════════════════════════════════════
settings:
  # ── 默认深度 ──
  # quick | standard | deep | full
  default_depth: standard

  # ── 默认语音 ──
  # xiaoxiao | yunxi | yunjian | xiaoyi | yunyang
  default_voice: xiaoxiao

  # ── 默认语速 ──
  # slow | normal | fast
  default_speed: normal

  # ── 默认时长模式 ──
  # auto: 根据深度自动决定
  # <数字>: 固定时长，如 8 表示 8 分钟，系统自适应深度
  default_duration: auto

  # ── 输出偏好 ──
  output:
    # 音频格式: mp3 | wav | ogg
    audio_format: mp3
    
    # 是否附带文稿
    include_transcript: true  # true | false
    
    # 文稿存入 Obsidian（需要 obsidian 技能）
    save_to_obsidian: false   # true | false

  # ── 搜索偏好 ──
  search:
    # 优先搜索源: auto | zlibrary | annas_archive | weread | ebook_search
    preferred_source: auto
    
    # 当电子书不可用时：skip | ask | use_summary
    fallback_mode: ask

  # ── 高级选项 ──
  advanced:
    # TTS 引擎: edge | openai | elevenlabs | volcengine
    tts_engine: edge
    
    # 每段最大字数（防止 TTS 截断，edge-tts 建议 ≤500）
    segment_max_chars: 500
    
    # 是否添加背景音乐（需要 ffmpeg）
    add_background_music: false
    
    # 背景音乐文件路径（当 add_background_music=true 时有效）
    background_music_path: ""
    
    # 音乐淡入/淡出秒数
    music_fade_seconds: 3
---
```

### 5.2 配置项速查总表

| 配置键 | 类型 | 默认值 | 可选值 | 说明 |
|---|---|---|---|---|
| `default_depth` | enum | `standard` | quick, standard, deep, full | 默认精读深度 |
| `default_voice` | enum | `xiaoxiao` | 见语音表 | 默认朗读语音 |
| `default_speed` | enum | `normal` | slow, normal, fast | 默认语速 |
| `default_duration` | str/int | `auto` | auto, 3~30 | 固定时长或自动 |
| `output.audio_format` | enum | `mp3` | mp3, wav, ogg | 音频文件格式 |
| `output.include_transcript` | bool | `true` | true, false | 是否附文稿 |
| `output.save_to_obsidian` | bool | `false` | true, false | 是否存 Obsidian |
| `search.preferred_source` | enum | `auto` | auto, zlibrary, annas_archive, weread, ebook_search | 优先搜索源 |
| `search.fallback_mode` | enum | `ask` | skip, ask, use_summary | 电子书不可用时 |
| `advanced.tts_engine` | enum | `edge` | edge, openai, elevenlabs, volcengine | TTS 引擎 |
| `advanced.segment_max_chars` | int | `500` | 100~1000 | TTS 分段上限 |
| `advanced.add_background_music` | bool | `false` | true, false | 是否添加背景音乐 |
| `advanced.background_music_path` | str | `""` | 文件路径 | 背景音乐文件 |
| `advanced.music_fade_seconds` | int | `3` | 0~10 | 音乐淡入淡出 |

### 5.3 临时配置覆盖（调用时）

用户可在调用时通过自然语言覆盖任何配置项——优先级：**调用参数 > 用户配置 > 系统默认**。

示例：
```
帮我解读《原子习惯》  # 使用所有默认配置

帮我解读《原子习惯》，深度解读  # 覆盖 default_depth → deep

帮我解读《原子习惯》，男声  # 覆盖 default_voice → yunxi

帮我解读《原子习惯》，20分钟精讲  # 覆盖 default_duration → 20, 深度自动为 full
```

---

## 6. 交互流程概览

### 6.1 完整执行流程

```
用户输入
  │
  ▼
[1. 意图解析]
  ├── 识别书名（从《》/ "" / 自然语言提取）
  ├── 解析参数（深度/时长/语音/语速）
  └── 合并用户配置
      │
      ▼
[2. 书籍获取]
  ├── 电子书搜索（ebook-search / 安娜的档案 / 微信读书）
  ├── 成功 → 全文提取
  └── 失败 → 按 fallback_mode 处理
      │
      ▼
[3. AI 精读]
  ├── 根据 depth 级别选择提示词模板
  ├── 提取核心观点 + 论据 + 金句
  ├── 控制字数在目标范围内
  └── 生成结构化脚本
      │
      ▼
[4. 时长校验]
  ├── 计算预估时长
  ├── 超出目标 ±1min？→ 裁剪/扩充脚本
  └── 验证通过 → 进入 TTS
      │
      ▼
[5. TTS 生成]
  ├── 按 segment_max_chars 分段
  ├── 配置 voice + rate
  ├── 逐段生成 → 合并音频
  ├── 可选：添加背景音乐
  └── 输出 MP3
      │
      ▼
[6. 交付]
  ├── 发送音频（飞书 / 本地保存 / CLI）
  ├── 可选：存入文稿到 Obsidian
  └── 输出时长确认
```

### 6.2 用户感知的最小路径（一句话场景）

```
👤 帮我解读《原子习惯》

🤖 💭（后台执行，用户无感等待 30~60 秒）
  ✓ 搜到书籍 ✔
  ✓ 提炼完成：4 个核心观点
  ✓ 生成 780 字脚本（标准版）
  ✓ Xiaoxiao 语音合成中...
  ✓ 背景音乐添加中...

📬 您的《原子习惯》解读已就绪 🔊
  时长：8 分 12 秒
  深度：标准版（4 个核心观点 + 1 句精华）
  语音：Xiaoxiao（温柔女声）
  
  [音频文件: atomic_habits_20260730.mp3]
  [文稿: atomic_habits_transcript.md]（附）
  
  想调整？回复：
  - 再讲深入一点 → 深度解读
  - 换个男声 → yunxi 版
  - 加快语速 → 快速版
```

### 6.3 典型用户场景矩阵

| 用户场景 | 调用方式 | 深度 | 时长 | 语音 | 输出 |
|---|---|---|---|---|---|
| 通勤路上 | 「解读《XX》」 | standard | ~8min | Xiaoxiao | 音频 |
| 快速筛选书单 | 「梗概《XX》」 | quick | ~3min | Yunxi | 音频+文稿 |
| 睡前学习 | 「深度解读《XX》」 | deep | ~15min | Xiaoyi, slow | 音频 |
| 读书会准备 | 「《XX》全书精讲，存储 Obsidian」 | full | ~25min | Yunxi | 音频+文稿 |
| 跑步听书 | 「《XX》，语速快，男声」 | standard | ~7min | Yunjian, fast | 音频 |
| 给孩子听 | 「《XX》，5分钟，简单点」 | quick | ~5min | Xiaoxiao, slow | 音频 |
