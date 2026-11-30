# 年龄段分级系统与产品配置方案设计 v1.0

> **版本**: 1.0
> **日期**: 2026-07-30
> **角色**: 产品功能设计说明书（面向 PM + 开发）
> **关联**: book-to-audio 技能扩展设计

---

## 目录

1. [设计目标与核心理念](#1-设计目标与核心理念)
2. [年龄段分级框架](#2-年龄段分级框架)
3. [SKILL.md 中 age_group 配置项设计](#3-skillmd-中-age_group-配置项设计)
4. [不同年龄段的声音映射表](#4-不同年龄段的声音映射表)
5. [同一本书多版本解读逻辑](#5-同一本书多版本解读逻辑)
6. [书单推荐系统设计](#6-书单推荐系统设计)
7. [用户切换年龄段的路径设计](#7-用户切换年龄段的路径设计)
8. [统一框架 vs 各自独立技能的选择](#8-统一框架-vs-各自独立技能的选择)
9. [可落地的配置文件格式设计](#9-可落地的配置文件格式设计)

---

## 1. 设计目标与核心理念

### 1.1 为什么需要年龄段分级

| 当前问题 | 年龄段分级解决 |
|----------|---------------|
| 同一本书对所有用户输出相同内容 | 儿童听到的不是简化版，成人听的不是幼稚版 |
| 语音风格固定（默认温柔女声） | 儿童用高亲和力语音，成人用沉稳专业语音 |
| 脚本难度不可调 | 词汇量/句子复杂度/概念深度按年龄自适应 |
| 书单不分层 | 推荐内容按年龄过滤，避免不适合的内容 |
| 家长给孩子听需要手动调 | 一键切换到儿童模式，保留成人配置 |

### 1.2 核心设计理念

```
1. 一套框架，全年龄覆盖   → 不拆成多个 skill，复用 pipeline
2. 年龄是全局参数         → 影响从脚本到声音到推荐的每一层
3. 自然语言处可感知年龄   → 「给我5岁女儿解读《小王子》」
4. 同一本书可多版本输出   → 成人和孩子听到的是不同内容
5. 自由切换，配置持久化   → 改一次年龄设定，后续都按此执行
```

### 1.3 年龄分级在 pipeline 中的影响范围

```
用户输入（含 age_group）
  │
  ▼
[参数解析层] ───→ age_group 提取
  │                   │
  ▼                   ▼
[脚本生成层]     ───→ 选择对应年龄的 prompt 模板
  │                   词汇表/句子复杂度/概念深度自适应
  ▼                   ▼
[TTS 引擎层]    ───→ 选择对应年龄的声音 + 语速 + 语调
  │                   ▼
[音频后处理]    ───→ 背景音乐风格切换（轻快 vs 沉稳）
  │                   ▼
[推荐系统]      ───→ 按年龄过滤和排序书单
  │
  ▼
[交付输出]
```

---

## 2. 年龄段分级框架

### 2.1 七级年龄段体系

| age_group 代码 | 名称 | 生理年龄 | 核心特征 | 设计定位 |
|---------------|------|---------|---------|---------|
| `toddler` | 婴幼儿 | 0-3岁 | 听觉敏感期，以韵律/拟声为主 | 亲子共听，培养语感 |
| `preschool` | 学龄前 | 3-6岁 | 故事感建立期，具象思维 | 睡前故事，品德启蒙 |
| `primary_lower` | 小学低年级 | 6-9岁 | 识字过渡期，逻辑萌芽 | 桥梁书，知识拓展 |
| `primary_upper` | 小学高年级 | 9-12岁 | 抽象思维开始，独立阅读 | 深度科普，经典启蒙 |
| `middle_school` | 初中 | 12-15岁 | 批判思维萌芽，追求酷感 | 社科人文，学科拓展 |
| `high_school` | 高中 | 15-18岁 | 深度学习，思辨能力 | 学术入门，经典深度读 |
| `adult` | 成人 | 18+ | 自主学习，效率导向 | 默认配置，商业/成长 |

### 2.2 按年龄的脚本参数映射

| age_group | 最大脚本时长 | 句子长度上限 | 词汇难度 | 概念复杂度 | 案例风格 |
|-----------|------------|-------------|---------|-----------|---------|
| toddler | 3-5 min | ≤8字/句 | 300词基础 | 无抽象概念 | 动物/家庭场景 |
| preschool | 5-8 min | ≤12字/句 | 800词常用 | 1层隐喻 | 故事角色代入 |
| primary_lower | 8-12 min | ≤20字/句 | 2000词 | 2层逻辑 | 校园/探险故事 |
| primary_upper | 10-15 min | ≤30字/句 | 4000词 | 因果关系 | 历史/科学案例 |
| middle_school | 12-18 min | 不限，但每段≤8句 | 6000词 | 多因多果 | 现实问题/争议 |
| high_school | 15-25 min | 不限 | 8000词 | 理论框架 | 学术引用/思辨 |
| adult | 3-30 min | 不限 | 不限 | 全深度 | 实用/商业/洞察 |

### 2.3 按年龄的深度等级映射

不同年龄段的用户，相同深度等级的实际感知不同：

```
深度等级名称          toddler    preschool  primary_l  primary_u  middle     high       adult
───────────────────────────────────────────────────────────────────────────────────
quick  (速览)         ✗          故事梗概    核心事実    结论先行    观点速览    论点概览   核心观点
standard (标准)       ✗          完整故事    知识拓展    逻辑串联    结构化分析  深度拆解   完整解读
deep (精读)           ✗          ✗          主题探究    批判视角    辩证分析    学术视角   系统精讲
full (全书精讲)       ✗          ✗           ✗          ✗          专题研究    全书透析   全书精讲

注: toddler 和 preschool 不分深度等级，只产出一个版本。
    primary_lower 及以上开始支持多级深度。
```

### 2.4 各年龄段内容适宜性过滤

| 内容类别 | toddler | preschool | primary_l | primary_u | middle | high | adult |
|---------|---------|-----------|-----------|-----------|--------|------|-------|
| 童话/寓言 | ✅ | ✅ | ✅ | ✅ | ⚠️ 批判性看 | ⚠️ 文学分析 | ✅ |
| 科普知识 | ❌ | ✅ 动植物 | ✅ 万物 | ✅ 宇宙/人体 | ✅ 理化/生物 | ✅ 全领域 | ✅ |
| 历史故事 | ❌ | ✅ 名人故事 | ✅ 历史名人 | ✅ 通史框架 | ✅ 古代史 | ✅ 近代/世界史 | ✅ |
| 商业/经济 | ❌ | ❌ | ❌ | ⚠️ 财商启蒙 | ✅ 基础经济 | ✅ 商业案例 | ✅ |
| 心理/成长 | ❌ | ✅ 情绪管理 | ✅ 社交技巧 | ✅ 青春期预备 | ✅ 心理建设 | ✅ 深度心理 | ✅ |
| 哲学/思辨 | ❌ | ❌ | ❌ | ⚠️ 哲理故事 | ⚠️ 伦理初探 | ✅ 哲学导论 | ✅ |
| 爱情/关系 | ❌ | ❌ | ❌ | ❌ | ⚠️ 适可而止 | ⚠️ 适度讨论 | ✅ |
| 暴力/悬疑 | ❌ | ❌ | ❌ | ❌ | ❌ | ⚠️ 经典文学 | ✅ |
| 政治/社会批判 | ❌ | ❌ | ❌ | ❌ | ⚠️ 适度 | ⚠️ 辩证 | ✅ |

注: ✅ = 适宜  ⚠️ = 需谨慎/特定角度  ❌ = 不适宜

---

## 3. SKILL.md 中 age_group 配置项设计

### 3.1 配置项设计

```yaml
# SKILL.md settings 中的 age_group 配置
settings:
  # ── 年龄段配置 ──
  # 可选值: toddler | preschool | primary_lower | primary_upper |
  #         middle_school | high_school | adult
  age_group: adult

  # ── age_group 子参数 ──
  age_group_config:
    # 自动选择深度等级（true=按年龄约束最佳深度，false=由 default_depth 决定）
    auto_depth: true

    # 多版本模式：同一本书只生成当前年龄组版本，还是同时生成多版本
    # single: 只生成当前年龄版本（默认）
    # multi_parent: 生成当前年龄 + 上一级年龄（家长对比听）
    # multi_all: 生成所有年龄版本（备课/研究场景）
    version_mode: single

    # 儿童友好模式（对 toddler~primary_upper 有效）
    child_safe:
      # 过滤不适合内容（基于内容适宜性表）
      filter_content: true
      # 过滤敏感词汇
      filter_sensitive_words: true
      # 自动添加家长引导语（如「可以和爸爸妈妈讨论一下...」）
      add_parent_guidance: true
```

### 3.2 配置项速查总表

| 配置键 | 类型 | 默认值 | 可选值 | 说明 |
|-------|------|--------|-------|------|
| `age_group` | enum | `adult` | 七级年龄段代码 | 全局年龄段设定 |
| `age_group_config.auto_depth` | bool | `true` | true, false | 是否根据年龄自动约束深度 |
| `age_group_config.version_mode` | enum | `single` | single, multi_parent, multi_all | 多版本生成模式 |
| `age_group_config.child_safe.filter_content` | bool | `true` | true, false | 是否过滤不适合内容 |
| `age_group_config.child_safe.filter_sensitive_words` | bool | `true` | true, false | 是否过滤敏感词汇 |
| `age_group_config.child_safe.add_parent_guidance` | bool | `true` | true, false | 是否添加家长引导语 |

### 3.3 配置优先级规则

```
调用参数中的 age_group 设置  >  SKILL.md settings  >  config.yaml 默认值  >  系统默认 adult

用户明确指定年龄时，以指定为准；未指定时，按用户配置走。
```

---

## 4. 不同年龄段的声音映射表

### 4.1 edge-tts 语音映射（默认方案）

| age_group | 推荐语音 | 语速 rate | 性别 | 风格描述 | 为什么选这个 |
|-----------|---------|-----------|------|---------|------------|
| `toddler` | zh-CN-XiaoshuangNeural | -20% | 女 | 温暖、轻柔、缓慢，像妈妈读绘本 | 最高亲和力，声音温暖柔软 |
| `preschool` | zh-CN-XiaoxiaoNeural | -15% | 女 | 温柔亲切，像幼儿园老师讲故事 | 情感丰富，适合童趣内容 |
| `primary_lower` | zh-CN-XiaoxiaoNeural | -10% | 女 | 清晰耐心，像班主任讲科普 | 咬字清晰，语速适中 |
| `primary_upper` | zh-CN-YunxiNeural | -5% | 男 | 沉稳可亲，像知识渊博的叔叔 | 男声增加权威感，适合知识拓展 |
| `middle_school` | zh-CN-YunjianNeural | +0% | 男 | 活力亲切，像学长分享经验 | 年轻感+活力，减少说教感 |
| `high_school` | zh-CN-YunyangNeural | +0% | 男 | 专业大气，像老师授课 | 正式但不刻板，适合深度内容 |
| `adult` | zh-CN-XiaoxiaoNeural | +0% | 女 | 温柔知性，默认配置 | 已是最成熟方案 |

### 4.2 备选语音与场景扩展

| age_group | 备选语音 1 | 备选语音 2 | 备选语音 3 | 特殊场景推荐 |
|-----------|-----------|-----------|-----------|------------|
| toddler | zh-CN-XiaoxiaoNeural (-25%) | — | — | 睡前故事用 Xiaoxiao -25% |
| preschool | zh-CN-XiaoyiNeural (-15%) | zh-CN-YunxiNeural (-15%) | — | 男声版本用 Yunxi 慢速 |
| primary_lower | zh-CN-YunjianNeural (-10%) | zh-CN-XiaoyiNeural (-10%) | — | 科普用 Yunjian 活力男声 |
| primary_upper | zh-CN-XiaoxiaoNeural (-5%) | zh-CN-YunjianNeural (+0%) | zh-CN-YunyangNeural (-5%) | 文学用 Xiaoxiao，科学用 Yunjian |
| middle_school | zh-CN-YunxiNeural (+0%) | zh-CN-XiaoxiaoNeural (+0%) | zh-CN-XiaoyiNeural (+0%) | 严肃话题用 Yunxi |
| high_school | zh-CN-YunyangNeural (+5%) | zh-CN-XiaoxiaoNeural (+0%) | zh-CN-YunxiNeural (+5%) | 讲座风格用 Yunyang 略快 |
| adult | zh-CN-YunxiNeural (+0%) | zh-CN-YunjianNeural (+10%) | zh-CN-XiaoyiNeural (+0%) | 商业用 Yunxi，科技用 Yunjian |

### 4.3 多引擎语音映射（跨引擎兼容）

| age_group | edge-tts | OpenAI TTS | Azure TTS | ElevenLabs |
|-----------|---------|------------|-----------|------------|
| toddler | Xiaoshuang -20% | alloy, speed=0.7 | zh-CN-XiaoshuangNeural, rate=-20% | Rachel, stability=80% |
| preschool | Xiaoxiao -15% | nova, speed=0.8 | zh-CN-XiaoxiaoNeural, rate=-15% | Dorothy, stability=70% |
| primary_lower | Xiaoxiao -10% | nova, speed=0.85 | zh-CN-XiaoxiaoNeural, rate=-10% | Dorothy, stability=65% |
| primary_upper | Yunxi -5% | echo, speed=0.9 | zh-CN-YunxiNeural, rate=-5% | Daniel, stability=60% |
| middle_school | Yunjian +0% | fable, speed=1.0 | zh-CN-YunjianNeural, rate=+0% | Adam, stability=55% |
| high_school | Yunyang +0% | onyx, speed=1.05 | zh-CN-YunyangNeural, rate=+0% | Adam, stability=50% |
| adult | Xiaoxiao +0% | nova, speed=1.0 | zh-CN-XiaoxiaoNeural, rate=+0% | Rachel, stability=45% |

### 4.4 声音参数与年龄的定量关系

```
语速公式：
  base_rate(age) = -25% + (age_index × 4%)    # age_index: 0=toddler, 6=adult
  toddler: -25% + 0×4% = -25%
  adult:   -25% + 6×4% = -1% ≈ +0%

语音亮度/音高：
  年龄越小 → 音高越高（更亮、更温暖）
  年龄越大 → 音高越低（更沉、更稳重）
  具体实现：通过均衡器（EQ）低频提升实现 → toddler +3dB @ 2-4kHz, adult +0dB

停顿频率：
  年龄越小 → 段落间停顿越长（给消化时间）
  toddler gap: 800ms | preschool: 600ms | primary: 500ms
  middle+: 400ms（与成人标准一致）
```

### 4.5 儿童声音场景附加参数（toddler ~ primary_upper）

| 参数 | toddler | preschool | primary_lower | primary_upper | 说明 |
|------|---------|-----------|---------------|---------------|------|
| 背景音乐类型 | 轻音乐盒/钢琴 | 欢快儿歌风 | 轻快原声 | 安静学习风 | BGM 随年龄从童趣→沉稳 |
| 背景音乐音量 | -30dB | -28dB | -26dB | -24dB | 儿童 BGM 更安静，不干扰注意力 |
| 句间停顿 | 800ms | 600ms | 500ms | 450ms | 年龄越小停顿越长 |
| 段落间提示音 | 🎵 叮咚 | 🎵 轻音 | 无 | 无 | 低龄儿童需提示过渡 |
| 开场白格式 | 「宝宝，今天的故事是...」 | 「小朋友们，今天我们要讲的是...」 | 「同学们好，今天我们来了解...」 | 「你好，今天我们要读的书是...」 | 称呼随年龄变化 |
| 互动引导 | 「宝宝摸一摸小兔子～」 | 「小朋友们猜猜看，接下来会发生什么？」 | 「你遇到过这样的情况吗？」 | 「想一想，如果是你会怎么做？」 | 随年龄从感观→思考 |

---

## 5. 同一本书多版本解读逻辑

### 5.1 多版本场景矩阵

| 书籍类型 | 成人版 | 儿童版 | 亲子互动版 |
|---------|-------|-------|-----------|
| 《小王子》 | 存在主义+人际关系+成长隐喻 | 友谊+责任感+用心看世界 | 分段交替：父母读一段→孩子听一段 |
| 《三体》 | 宇宙社会学+技术哲学 | ✗ 不适合（仅限 middle_school+) | ✗ |
| 《夏洛的网》 | 生命与死亡的文学主题 | 友谊+助人+农场动物故事 | 共听版：每章后有讨论问题 |
| 《原则》 | 决策框架+系统思维 | ✗ 不适合（仅限 high_school+) | ✗ |
| 《西游记》 | 佛道斗争+社会讽刺 | 勇敢+团结+取经冒险 | 亲子版：听故事→聊内涵 |
| 《人类简史》 | 认知革命+农业革命+科学革命 | ✗ 不适合（仅限 primary_upper+) | ✗ |

### 5.2 多版本生成架构

```
同一本书
  │
  ├──→ adult 版本 pipeline
  │      prompt: standard/deep prompt （成人版）
  │      输出: 深度分析 + 批判思维 + 实践建议
  │      时长: 8-30 min
  │
  ├──→ children 版本 pipeline（适用于 toddler ~ primary_upper）
  │      prompt: children prompt + 原始内容的"儿童化压缩"  
  │      输出: 故事线简写 + 道理点明 + 互动提问
  │      时长: 3-12 min
  │
  └──→ teen 版本 pipeline（适用于 middle_school ~ high_school）
         prompt: teen prompt（尊重智力但关注兴趣）
         输出: 核心知识 + 关联现实 + 适度深度
         时长: 10-20 min
```

### 5.3 儿童化内容处理规则

当 adult 版内容需转为儿童版时，按以下规则处理：

| 处理规则 | 说明 | 示例（成人原文 → 儿童版） |
|---------|------|--------------------------|
| **简化句法** | 复合句拆为简单句 | 「虽然市场波动难以预测，但通过分散投资可以降低风险」→「投资有涨有跌。把钱分开放，就不会全亏掉。」 |
| **降低词汇** | 专业术语换日常表达 | 「边际效应递减」→「一样东西越吃越不香」 |
| **具象化** | 抽象概念用比喻/故事 | 「熵增定律」→「你的房间不收拾就会越来越乱，这就是熵」 |
| **去暴力/恐惧** | 血腥/恐怖内容淡处理 | 「他被处决了」→「他离开了这个世界」 |
| **正向结尾** | 每个版本必须有正向启发 | 原文中性结尾 → 添加「所以我们学到了...」 |
| **互动嵌入** | 每2-3分钟一个问题 | 「你猜接下来发生了什么？」 |
| **价值观标注** | 点明故事背后的道理 | 「这个故事教会我们：诚信很重要」 |

### 5.4 multi_parent 模式设计

当 version_mode=multi_parent 时，同时生成：

```
输出包：_小王子_20260730/
├── adult_version.mp3          # 成人版（家长自己听）
├── children_version.mp3       # 儿童版（孩子听）
├── parent_guide.md            # 家长指南：含版本差异对照表 + 亲子讨论问题
│
家长指南内容结构：
  ──────────────────────────────────────────────
  # 《小王子》亲子解读家长指南
  
  ## 版本差异速览
  | 主题 | 成人版说了什么 | 儿童版说了什么 |
  |-----|--------------|--------------|
  | 玫瑰 | 亲密关系中的占有与自由 | 爱一个人要用心去了解她 |
  | 狐狸 | 驯养即建立连接 | 好朋友是慢慢相处出来的 |
  
  ## 与孩子讨论的问题
  1. 听完这个故事，你最喜欢哪个角色？
  2. 你觉得小王子为什么要回他的星球？
  
  ## 延伸活动建议
  - 画一画你心中的小王子
  - 一起种一盆花，观察它的成长
  ──────────────────────────────────────────────
```

### 5.5 多版本生成的用户交互流程

```
用户：「给我和女儿一起解读《小王子》，她6岁」
  │
  ▼
[系统解析]
  age_group 主设定 = adult（用户的默认）
  但 detected_child = 6岁 → primary_lower
  version_mode 临时 = multi_parent
  │
  ▼
[并行生成]
  ├── adult 版脚本 → TTS → adult_version.mp3
  └── primary_lower 版脚本 → TTS → children_version.mp3
                     └── → 自动生成 parent_guide.md
  │
  ▼
[交付]
  📦 交付包：
    ✅ 您的成人版解读 (12:30)
    ✅ 给女儿的儿童版解读 (6:15)
    ✅ 亲子讨论指南（已就绪）
  
  💡 建议：先自己听成人版掌握框架，
     再陪女儿听儿童版并一起讨论。
```

---

## 6. 书单推荐系统设计

### 6.1 推荐算法架构

```
用户画像
  ├── age_group（核心过滤维度）
  ├── 已读书籍列表（排除推荐）
  ├── 偏好标签（从历史解读中提取）
  └── 深度偏好（quick/standard/deep）
        │
        ▼
[三层过滤引擎]
  Layer 1: 年龄适宜性过滤
    ── 排除 content_rating 不匹配的书
    ── 只保留 age_group.min_age ≤ 用户年龄 的书籍
  
  Layer 2: 多维匹配
    ── 内容类别匹配（如用户喜欢科普 → 推更多科普）
    ── 同一作者/系列连载
    ── 同类书高评分（其他同龄用户好评）
  
  Layer 3: 多样性扩展
    ── 跨类别推荐（防止信息茧房）
    ── 难度梯度（推一本难一点/简单一点的）
    ── 随机惊喜（偶尔推一本完全不同的）
        │
        ▼
[输出]
  推荐书单（按 age_group 格式化展示）
```

### 6.2 书籍年龄分级标注（content_rating）

每本书需标注最低适宜年龄：

```yaml
# 书籍元数据中的年龄标注
book_metadata:
  title: "《小王子》"
  author: "圣埃克苏佩里"
  content_rating:
    min_age: preschool       # 最低从 preschool 可听
    ideal_range:             # 每个年龄段的解读角度
      preschool: "友谊与冒险故事"
      primary_lower: "用心看世界"
      primary_upper: "责任与关系"
      middle_school: "成人世界的荒诞"
      high_school: "存在主义文学入门"
      adult: "爱与责任的存在主义解读"
    not_recommended_below: primary_lower  # 学前版简化版, toddler 不适合
```

### 6.3 推荐书单分类体系

| 类别 | toddler | preschool | primary_l | primary_u | middle | high | adult |
|------|---------|-----------|-----------|-----------|--------|------|-------|
| 童话故事 | ✅ 经典短篇 | ✅ 安徒生/格林 | ✅ 长篇童话 | ⚠️ 已过渡 | ❌ | ❌ | ⚠️ 文学分析 |
| 动物故事 | ✅ 拟声 | ✅ 拟人故事 | ✅ 动物科普 | ✅ 动物社会 | ✅ 动物行为 | ✅ 生命科学 | ✅ 动物权利 |
| 科学启蒙 | ❌ | ✅ 自然观察 | ✅ 万物原理 | ✅ 宇宙/人体 | ✅ 理化生 | ✅ 前沿科学 | ✅ 全领域 |
| 历史人文 | ❌ | ✅ 节日故事 | ✅ 历史名人 | ✅ 古代文明 | ✅ 近代史 | ✅ 全球史 | ✅ 深度历史 |
| 成长励志 | ❌ | ✅ 情绪管理 | ✅ 社交勇气 | ✅ 青春期 | ✅ 自我认知 | ✅ 人生规划 | ✅ 职业/成长 |
| 商业经济 | ❌ | ❌ | ❌ | ⚠️ 零花钱 | ✅ 基础经济 | ✅ 商业案例 | ✅ 投资/管理 |
| 文学经典 | ❌ | ⚠️ 简写版 | ✅ 改写版 | ✅ 少儿版 | ✅ 原版精读 | ✅ 文学分析 | ✅ 深度鉴赏 |
| 哲学思辨 | ❌ | ❌ | ❌ | ⚠️ 哲理故事 | ⚠️ 伦理萌芽 | ✅ 哲学入门 | ✅ 系统哲学 |

### 6.4 推荐输出格式

```yaml
# 按年龄组格式化的推荐输出
recommendations:
  age_group: primary_lower
  user_name: "乐乐"           # 个性化称呼
  season: "summer"            # 季节性推荐（暑期书单）
  
  picks_for_you:
    - title: "《夏洛的网》"
      reason: "你以前听过《小猪佩奇》，这本也是关于小猪的故事，但更感人！"
      estimated_duration: "8分钟"
      reading_level: "适合6-8岁"
    
    - title: "《神奇校车：穿越飓风》"
      reason: "你喜欢恐龙和天气，这本讲飓风是怎么形成的"
      estimated_duration: "6分钟"
      reading_level: "适合7-9岁"
  
  parent_tips:
    - "《夏洛的网》可以和孩子聊聊友谊和告别"
    - "《神奇校车》系列适合激发对科学的兴趣"
```

### 6.5 冷启动推荐（新用户无历史）

| age_group | 默认推荐策略 |
|-----------|------------|
| toddler | 经典绘本 + 韵律儿歌（字数最短，时长最短） |
| preschool | 经典童话 + 情感教育故事 |
| primary_lower | 桥梁书 + 基础科普（神奇校车系列） |
| primary_upper | 少儿文学 + 百科知识（小牛顿系列） |
| middle_school | 青少年小说 + 学科入门 |
| high_school | 经典名著 + 思维训练 |
| adult | 畅销书 + 自我提升 + 商业经典 |

---

## 7. 用户切换年龄段的路径设计

### 7.1 切换方式矩阵

| 切换方式 | 持久性 | 优先级 | 适用场景 | 示例 |
|---------|--------|-------|---------|------|
| **A. 一句话覆盖** | 仅本次调用 | 最高 | 临时给其他人听 | 「给我6岁女儿解读《夏洛的网》」 |
| **B. SKILL.md settings** | 持久（本 skill） | 中 | 长期切换收听模式 | 修改 age_group: primary_lower |
| **C. 调用参数** | 仅本次调用 | 高 | 明确指定年龄 | `age_group=preschool` 参数 |
| **D. 切换命令** | 持久（本 skill） | 中 | 临时切换后恢复 | 「切换年龄到小学高年级」「切回成人」 |
| **E. 多用户配置** | 持久（分用户） | 中 | 家庭共用 | 爸爸 adult / 女儿 primary_lower 分别保存 |

### 7.2 自然语言年龄解析规则

| 用户说法 | 解析结果 |
|---------|---------|
| 「给我 **5岁** 儿子读...」 | age_group=preschool |
| 「**三年级的** 孩子听的版本」 | age_group=primary_lower |
| 「**初中的** 孩子能听懂吗」 | age_group=middle_school |
| 「**成人版**」 | age_group=adult |
| 「**给小朋友** 讲这个」 | age_group=preschool |
| 「**青少年** 版本」 | age_group=middle_school |
| 「**育儿** 角度解读」 | age_group=adult（但内容侧重育儿话题） |
| 「**亲子**版本」 | version_mode=multi_parent |
| 「**宝宝** 听的」 | age_group=toddler |
| 「像**给高中生**讲课那样」 | age_group=high_school |

### 7.3 切换命令设计

```bash
# 方式 1: 自然语言切换（在对话中）
「切换到儿童模式」
「给我切换成小学低年级版本」
「切回成人」
「我现在想听幼儿版」

# 方式 2: 显式切换命令
「book-to-audio switch-age preschool」
「book-to-audio switch-age primary_lower」
「book-to-audio switch-age adult」

# 方式 3: 临时覆盖（仅本次）
「book-to-audio: 帮我解读《XXX》，age_group=preschool」
```

### 7.4 切换反馈与确认

```
用户：「切换到儿童模式」
  │
  ▼
系统：「已切换到 **学龄前（3-6岁）** 模式。
  ├── 语音：Xiaoxiao 慢速（-15%）
  ├── 时长：最长 8 分钟
  ├── 内容：自动过滤不适合内容
  ├── 推荐书单：已切换为适合 3-6 岁的类别
  │
  💡 下次解读会自动使用此配置。
  💡 如需临时给大人听，可以说「用成人版解读《XXX》」。
```

### 7.5 多用户家庭配置方案（进阶）

```yaml
# config.yaml 中的多用户配置
users:
  default: adult               # 默认用户为成人模式
  
  profiles:
    dad:
      age_group: adult
      default_voice: yunxi
      default_speed: normal
    
    mom:
      age_group: adult
      default_voice: xiaoxiao
      default_speed: normal
    
    xiaoming:
      age_group: primary_lower
      default_voice: xiaoxiao
      default_speed: "-10%"
      child_safe: true
    
    xiaohong:
      age_group: preschool
      default_voice: xiaoxiao
      default_speed: "-15%"
      child_safe: true

# 调用时切换用户
# 「用 xiaoming 的配置解读《夏洛的网》」
# 「切换到 xiaoming 的用户配置」
```

---

## 8. 统一框架 vs 各自独立技能的选择

### 8.1 方案对比

| 维度 | 方案 A：统一框架（推荐） | 方案 B：独立 skill |
|------|------------------------|------------------|
| **架构** | 一个 skill，age_group 作为参数 | 7 个 skill：book-to-audio-toddler / -preschool / ... |
| **维护成本** | 低 — 改一处影响所有年龄 | 高 — 每个 age 要同步修改 |
| **pipeline 复用率** | 100% — 共享获取/TTS/后处理 | 低 — 各 skill 独立维护 pipeline |
| **代码复杂度** | 中等 — 需条件分支 | 低 — 每个 skill 逻辑简单 |
| **配置管理** | 集中 — 一个 config.yaml | 分散 — 7 个 config 需同步 |
| **提示词模板** | 共享目录 + 年龄前缀命名 | 每个 skill 有自己的 prompts/ |
| **用户切换** | 一行配置切换 | 需切换 skill / 加载不同的 skill |
| **推荐系统** | 整合到一个推荐引擎 | 各自推荐，跨年龄推荐困难 |
| **多版本支持** | 原生支持 multi_parent | 需要 skill 间通信机制 |
| **Hermes 调用** | 一句话，年龄自动推导 | 需指定具体 skill 名称 |
| **入门门槛** | 低 — 一个入口点 | 高 — 用户需知道哪个 skill 名 |
| **测试覆盖** | 一个测试套件覆盖所有年龄 | 7 个测试套件 |

### 8.2 决策：采用方案 A（统一框架）

**理由**：

1. **pipeline 完全复用** — 书籍获取、格式统一、TTS 引擎、音频后处理、分发输出，这些和年龄无关，不应重复实现
2. **切换成本趋近于零** — age_group 只是一个参数，用户改一行配置或一句话就完成切换
3. **多版本原声支持** — multi_parent 模式需要在同一个 skill 内同时走两条 generation path，独立 skill 无法自然实现
4. **推荐系统需要全局视角** — 跨年龄推荐（如「你孩子读完这个，可以看看适合你的这本」）需要统一的推荐引擎
5. **维护负担最小化** — 7 份 prompt 模板 + 7 份 config + 7 份测试 = 灾难性的维护负债

### 8.3 统一框架的内部组织

```yaml
# 年龄相关的内容按目录/文件前缀组织，而非分散到不同 skill

book-to-audio/
├── SKILL.md
├── config.yaml
│   └── age_group 节（新增）
│
├── prompts/
│   ├── children/                    # toddler ~ primary_upper 的 prompts
│   │   ├── toddler_mode.txt
│   │   ├── preschool_mode.txt
│   │   ├── primary_lower_mode.txt
│   │   └── primary_upper_mode.txt
│   ├── teen/                        # middle_school ~ high_school 的 prompts
│   │   ├── middle_school_mode.txt
│   │   └── high_school_mode.txt
│   ├── adult/                       # adult 的 prompts
│   │   ├── speed_mode.txt           # (复用现有)
│   │   ├── standard_mode.txt
│   │   ├── deep_mode.txt
│   │   └── full_mode.txt
│   └── chapter_summary.txt          # 年龄无关，共享
│
├── references/
│   ├── age-group-design.md          # 本文档
│   ├── age-voice-mapping.md         # 声音映射表（可由本文档拆分）
│   └── ... 其他已有参考
│
├── scripts/
│   ├── age_router.py                # 新增：age_group → prompt/声音/参数路由
│   ├── content_filter.py            # 新增：内容适宜性过滤
│   ├── children_script_adapter.py   # 新增：成人内容→儿童版适配器
│   ├── parent_guide_generator.py    # 新增：亲子家长指南生成
│   └── ... 其他已有脚本
```

### 8.4 例外情况：何时应该拆分成独立 skill

虽然推荐统一框架，但以下情况可以考虑独立 skill：

1. **toddler（0-3岁）**：管道差异极大（纯韵律+无概念+极短内容），可以考虑独立 skill `book-to-audio-baby`
2. **用户群体单一**：如果你的用户只服务特定年龄（如仅儿童教育产品），独立 skill 更轻量
3. **第三方面向特定年龄的集成**：如对接某个儿童内容平台，独立 skill 更便于单独发布

**建议**：先做统一框架，当 toddler 特殊逻辑超过 40% 的 pipeline 时再抽离。

---

## 9. 可落地的配置文件格式设计

### 9.1 config.yaml 完整配置（新增 age 节）

```yaml
# config.yaml — Book-to-Audio 全局配置（含 age_group）
# 路径：~/.hermes/skills/productivity/book-to-audio/config.yaml

# === 年龄段配置（新增） ===
age_group:
  # 全局默认年龄段
  default: adult                       # toddler | preschool | primary_lower | primary_upper
                                       # | middle_school | high_school | adult
  # 多版本模式
  version_mode: single                 # single | multi_parent | multi_all
  
  # 七级年龄段详细配置
  levels:
    toddler:
      name: "婴幼儿"
      age_range: "0-3岁"
      max_duration_min: 5
      default_depth: null              # 不分深度，始终产出一个版本
      sentence_max_chars: 8
      ai_prompt_template: "prompts/children/toddler_mode.txt"
      voice:
        engine: edge-tts
        primary: "zh-CN-XiaoshuangNeural"
        speed_rate: "-20%"
        gap_between_segments_ms: 800
      bgm:
        style: "轻音乐盒/钢琴"
        volume_db: -30
      content_filter: strict           # strict | moderate | off
      add_parent_guidance: true
      recommendation_categories:       # 推荐类别限制
        - 童话故事
        - 动物故事
        - 韵律儿歌
      max_results: 5                   # 推荐结果数限制
    
    preschool:
      name: "学龄前"
      age_range: "3-6岁"
      max_duration_min: 8
      default_depth: null
      sentence_max_chars: 12
      ai_prompt_template: "prompts/children/preschool_mode.txt"
      voice:
        engine: edge-tts
        primary: "zh-CN-XiaoxiaoNeural"
        speed_rate: "-15%"
        gap_between_segments_ms: 600
      bgm:
        style: "欢快儿歌风"
        volume_db: -28
      content_filter: strict
      add_parent_guidance: true
      recommendation_categories:
        - 童话故事
        - 动物故事
        - 科学启蒙
        - 成长励志
      max_results: 8
    
    primary_lower:
      name: "小学低年级"
      age_range: "6-9岁"
      max_duration_min: 12
      supported_depths: [quick, standard, deep]
      sentence_max_chars: 20
      ai_prompt_template: "prompts/children/primary_lower_mode.txt"
      voice:
        engine: edge-tts
        primary: "zh-CN-XiaoxiaoNeural"
        speed_rate: "-10%"
        gap_between_segments_ms: 500
      bgm:
        style: "轻快原声"
        volume_db: -26
      content_filter: moderate          # moderate: 仅过滤暴力/恐怖/不适宜
      add_parent_guidance: true
      recommendation_categories:
        - 童话故事
        - 动物故事
        - 科学启蒙
        - 历史人文
        - 成长励志
        - 文学经典
      max_results: 10
    
    primary_upper:
      name: "小学高年级"
      age_range: "9-12岁"
      max_duration_min: 15
      supported_depths: [quick, standard, deep]
      sentence_max_chars: 30
      ai_prompt_template: "prompts/children/primary_upper_mode.txt"
      voice:
        engine: edge-tts
        primary: "zh-CN-YunxiNeural"
        speed_rate: "-5%"
        gap_between_segments_ms: 450
      bgm:
        style: "安静学习风"
        volume_db: -24
      content_filter: moderate
      add_parent_guidance: false
      recommendation_categories:
        - 动物故事
        - 科学启蒙
        - 历史人文
        - 成长励志
        - 文学经典
        - 商业经济
        - 哲学思辨
      max_results: 12
    
    middle_school:
      name: "初中"
      age_range: "12-15岁"
      max_duration_min: 18
      supported_depths: [quick, standard, deep, full]
      ai_prompt_template: "prompts/teen/middle_school_mode.txt"
      voice:
        engine: edge-tts
        primary: "zh-CN-YunjianNeural"
        speed_rate: "+0%"
        gap_between_segments_ms: 400
      bgm:
        style: "轻原声或无"
        volume_db: -20
      content_filter: light            # light: 仅过滤极端内容
      add_parent_guidance: false
      recommendation_categories: all   # 除 adult-only 类别外全部开放
    
    high_school:
      name: "高中"
      age_range: "15-18岁"
      max_duration_min: 25
      supported_depths: [quick, standard, deep, full]
      ai_prompt_template: "prompts/teen/high_school_mode.txt"
      voice:
        engine: edge-tts
        primary: "zh-CN-YunyangNeural"
        speed_rate: "+0%"
        gap_between_segments_ms: 400
      bgm:
        style: "无"
        volume_db: 0
      content_filter: light
      add_parent_guidance: false
      recommendation_categories: all
    
    adult:
      name: "成人"
      age_range: "18+"
      max_duration_min: 30
      supported_depths: [quick, standard, deep, full]
      ai_prompt_template: ""           # 使用原有的 standard/deep 模板
      voice:
        engine: edge-tts
        primary: "zh-CN-XiaoxiaoNeural"
        speed_rate: "+0%"
        gap_between_segments_ms: 400
      bgm:
        style: "可选"
        volume_db: -20
      content_filter: off
      add_parent_guidance: false
      recommendation_categories: all

# === 多用户配置（可选） ===
users:
  enabled: false                       # true 后启用多用户配置
  profiles: {}

# === 内容过滤器配置 ===
content_filter:
  strict:
    blocked_categories:                # strict 下禁用的类别
      - 暴力/悬疑
      - 爱情/关系
      - 政治/社会批判
      - 商业/经济
    blocked_keywords:
      - "死亡"                         # toddler 级过滤
      - "杀人"
      - "战争"
      - "离婚"
    allow_with_parent: true            # 家长陪同可放宽（需标注 ⚠️）
  moderate:
    blocked_categories:
      - 暴力/悬疑
    blocked_keywords: []               # 不按关键词过滤
  light:
    blocked_categories: []             # 仅过滤成人限定的极端内容
    
# === 脚本生成（新增 age 引用） ===
script_generation:
  default_mode: "standard"
  # 各年龄段的 prompt 选择规则：
  prompt_selection:
    rule: "age_based"                  # age_based | depth_only | combined
    # 当 age_based 时：age_group 优先于 depth
    # 如果 age_group 不支持所选 depth，降级到该 age 的最高支持 depth
```

### 9.2 SKILL.md 新增 age 相关 settings

```yaml
# SKILL.md 新增 settings 块
settings:
  # ── 年龄段 ──
  age_group: adult
  age_group_config:
    auto_depth: true
    version_mode: single
    child_safe:
      filter_content: true
      filter_sensitive_words: true
      add_parent_guidance: true
  
  # ── 默认深度（保留原有） ──
  default_depth: standard
  
  # ── 默认语音（保留原有） ──
  default_voice: xiaoxiao
  
  # ── 默认语速（保留原有） ──
  default_speed: normal
  
  # ── 输出偏好（保留原有） ──
  output:
    audio_format: mp3
    include_transcript: true
    save_to_obsidian: false
```

### 9.3 prompt 文件命名与设计规范

```
prompts/
├── children/
│   ├── toddler_mode.txt              # 0-3岁：韵律+拟声+极短句
│   │   内容结构: 开场歌→故事→互动→晚安歌
│   │   格式: 纯口语，每句≤8字，全文≤300字
│   │
│   ├── preschool_mode.txt            # 3-6岁：完整故事+简单道理
│   │   内容结构: 问候→开场→故事→道理→提问→结尾
│   │   格式: 口语化，每句≤12字，全文≤600字
│   │
│   ├── primary_lower_mode.txt        # 6-9岁：知识+故事+互动
│   │   内容结构: 开场→3个知识点→1个故事→思考→互动
│   │   格式: 半口语，每句≤20字，全文≤1000字
│   │
│   └── primary_upper_mode.txt        # 9-12岁：逻辑+观点+拓展
│   │   内容结构: 引入→2个观点→论据→相关拓展→启发
│   │   格式: 半正式，每句≤30字，全文≤1500字
│
├── teen/
│   ├── middle_school_mode.txt        # 12-15岁：深度+关联+酷感
│   │   内容结构: 痛点引入→3个层次→现实案例→行动指引
│   │   格式: 如学长对话，有态度但不说教
│   │
│   └── high_school_mode.txt          # 15-18岁：理论+批判+延伸
│   │   内容结构: 框架介绍→理论拆解→批判视角→延伸阅读
│   │   格式: 正式但不刻板，允许学术词汇但需解释
│
└── adult/                            # 18+：原有的 prompt 保持不变
    ├── speed_mode.txt
    ├── standard_mode.txt
    ├── deep_mode.txt
    └── full_mode.txt
```

### 9.4 age_router.py 路由逻辑

```python
# scripts/age_router.py — 年龄路由核心逻辑（伪代码）

class AgeRouter:
    """根据 age_group 决定 prompt / voice / 参数"""
    
    LEVELS = ["toddler", "preschool", "primary_lower", "primary_upper",
              "middle_school", "high_school", "adult"]
    
    def __init__(self, age_group: str, config: dict):
        self.age_group = age_group
        self.age_config = config["age_group"]["levels"][age_group]
        self.script_config = config["script_generation"]
    
    def get_prompt_path(self, depth: str) -> str:
        """根据 age + depth 返回 prompt 文件路径"""
        if self.age_group in ("toddler", "preschool"):
            # 不分深度，始终一个版本
            return self.age_config["ai_prompt_template"]
        
        if self.age_group in ("primary_lower", "primary_upper", 
                              "middle_school", "high_school"):
            # 检查 depth 是否在 supported_depths 中
            if depth not in self.age_config.get("supported_depths", []):
                # 降级：取小于目标深度的最高支持深度
                depth = self._fallback_depth(depth)
            return f"prompts/{self._prompt_dir()}/{depth}_mode.txt"
        
        # adult：使用原有的 prompt 路径
        return f"prompts/{depth}_mode.txt"
    
    def get_voice_config(self, engine: str) -> dict:
        """返回 TTS 引擎对应的年龄语音配置"""
        voice_cfg = self.age_config["voice"]
        return {
            "voice": voice_cfg["primary"],
            "rate": voice_cfg["speed_rate"],
            "gap_ms": voice_cfg["gap_between_segments_ms"]
        }
    
    def filter_recommendations(self, books: list) -> list:
        """按年龄过滤推荐书单"""
        categories = self.age_config.get("recommendation_categories", [])
        if categories == "all":
            return books
        return [b for b in books if b.get("category") in categories]
    
    def _fallback_depth(self, requested_depth: str) -> str:
        depths = self.age_config.get("supported_depths", ["quick"])
        depth_order = {"quick": 0, "standard": 1, "deep": 2, "full": 3}
        req_idx = depth_order.get(requested_depth, 1)
        # 找到 ≤ req_idx 的最高支持深度
        supported = sorted(depths, key=lambda d: depth_order.get(d, 0))
        fallback = supported[0]
        for d in supported:
            if depth_order.get(d, 0) <= req_idx:
                fallback = d
        return fallback
    
    def get_bgm_config(self) -> dict:
        """返回年龄对应的背景音乐配置"""
        return {
            "style": self.age_config["bgm"]["style"],
            "volume_db": self.age_config["bgm"]["volume_db"]
        }
    
    def get_content_filter_level(self) -> str:
        """返回该年龄的内容过滤级别"""
        return self.age_config.get("content_filter", "off")
```

### 9.5 自然语言年龄解析规则（给脚本用）

```python
# scripts/age_parser.py — 从自然语言提取 age_group

AGE_PATTERNS = [
    # 精确年龄 → 映射
    (r"(\d+)\s*岁", lambda m: age_from_number(int(m.group(1)))),
    # 年级 → 映射
    (r"(学前|[幼小]*班|幼儿园)", "preschool"),
    (r"[一二三1-3]\s*年级", "primary_lower"),
    (r"[四五六4-6]\s*年级", "primary_upper"),
    (r"(初一|初二|初三|[七八九7-9]\s*年级)", "middle_school"),
    (r"(高一|高二|高三|[十十一十二10-12]\s*年级)", "high_school"),
    # 年龄组关键词
    (r"(宝宝|婴儿|幼儿|小小朋友)", "toddler"),
    (r"(小朋友|小孩|孩子|少儿)", lambda ctx: infer_from_context(ctx)),
    (r"(青少年|少年|中学生)", "middle_school"),
    (r"(高中生|高中)", "high_school"),
    (r"(成人|大人|成年人|成年)", "adult"),
    # 模式关键词
    (r"(儿童|亲子|给孩子|宝宝)", lambda ctx: infer_from_context(ctx)),
    (r"(育儿|家长|父母|带孩子)", "adult"),
]

def age_from_number(age: int) -> str:
    if age <= 3: return "toddler"
    elif age <= 6: return "preschool"
    elif age <= 9: return "primary_lower"
    elif age <= 12: return "primary_upper"
    elif age <= 15: return "middle_school"
    elif age <= 18: return "high_school"
    else: return "adult"

def infer_from_context(context: str) -> str:
    """根据上下文推断（如「给我孩子解读」→ 按用户默认配置中的 child 设定）"""
    # 如果用户配置中有 child 设定，返回 child 的 age_group
    # 否则返回 primary_lower（最常用的儿童年龄段）
    return "primary_lower"
```

### 9.6 多版本并行生成的流水线编排

```python
# scripts/age_orchestrator.py — 多版本编排（伪代码）

class AgeOrchestrator:
    """
    处理多版本生成场景：
    - single: 仅按当前 age_group 生成
    - multi_parent: 同时生成 adult + child 版本 + 家长指南
    - multi_all: 生成所有年龄版本
    """
    
    def __init__(self, config: dict, book_content: str):
        self.config = config
        self.book_content = book_content
    
    def generate(self, 
                 primary_age: str,
                 version_mode: str,
                 depth: str) -> dict:
        """主入口：返回多版本输出"""
        
        if version_mode == "single":
            return {
                "versions": {
                    primary_age: self._generate_single(primary_age, depth)
                }
            }
        
        elif version_mode == "multi_parent":
            child_age = self._infer_child_age(primary_age)
            adult_content = self._generate_single("adult", depth)
            child_content = self._generate_single(child_age, 
                                                  self._child_depth(child_age, depth))
            guide = self._generate_parent_guide(adult_content, child_content)
            
            return {
                "versions": {
                    "adult": adult_content,
                    child_age: child_content
                },
                "parent_guide": guide
            }
        
        elif version_mode == "multi_all":
            versions = {}
            for age in ["toddler", "preschool", "primary_lower", 
                        "primary_upper", "middle_school", 
                        "high_school", "adult"]:
                age_depth = self._child_depth(age, depth) if age != "adult" else depth
                versions[age] = self._generate_single(age, age_depth)
            
            return {"versions": versions}
    
    def _generate_single(self, age: str, depth: str) -> dict:
        """单版本生成"""
        router = AgeRouter(age, self.config)
        prompt_path = router.get_prompt_path(depth)
        voice_config = router.get_voice_config(self.config["tts"]["default_engine"])
        
        # → 调用 LLM 生成脚本
        # → 调用 TTS 合成音频
        # → 后处理
        # → 返回 {script, audio_path, duration, voice_info, ...}
    
    def _generate_parent_guide(self, adult: dict, child: dict) -> str:
        """生成亲子家长指南"""
        # → 对比两个版本的差异
        # → 提取关键词汇对照
        # → 生成讨论问题
        # → 返回 markdown 格式的家长指南
```

---

## 附录 A: 实施路线图

| 阶段 | 内容 | 预估工作量 | 依赖 |
|------|------|-----------|------|
| **P0 基础** | config.yaml 增加 age 节 + 默认 adult | 0.5天 | 架构设计完成 |
| **P1 prompt** | 编写 children/ 和 teen/ 的 6 个 prompt 模板 | 2天 | P0 |
| **P2 路由** | age_router.py + age_parser.py | 1天 | P0 |
| **P3 多版本** | age_orchestrator.py + parent_guide_generator.py | 2天 | P1+P2 |
| **P4 推荐** | 推荐引擎加入年龄过滤 | 1天 | P0 |
| **P5 切换** | 切换命令 + 多用户配置 | 1天 | P0 |
| **P6 测试** | 各年龄段测试用例 | 1.5天 | P0-P5 |

## 附录 B: 年龄分级关键词国际对照

| 本系统代码 | 中文名称 | English | 年龄 | 对应年级(中国) |
|-----------|---------|---------|------|--------------|
| toddler | 婴幼儿 | Toddler / Baby | 0-3 | — |
| preschool | 学龄前 | Preschool / Kindergarten | 3-6 | 幼儿园 |
| primary_lower | 小学低年级 | Lower Elementary | 6-9 | 1-3年级 |
| primary_upper | 小学高年级 | Upper Elementary | 9-12 | 4-6年级 |
| middle_school | 初中 | Middle School | 12-15 | 7-9年级 |
| high_school | 高中 | High School | 15-18 | 10-12年级 |
| adult | 成人 | Adult / General | 18+ | — |
