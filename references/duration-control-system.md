# 时长控制系统设计文档 — 用户指定时长→系统自动匹配内容量

> **版本**: 1.0
> **日期**: 2026-07-30
> **角色**: 技术产品设计说明书
> **关联**: book-to-audio 技能 — 时长控制子系统

---

## 目录

1. [设计目标与核心原则](#1-设计目标与核心原则)
2. [字数→时长映射表（不同年龄段/场景的语速系数）](#2-字数时长映射表)
3. [用户指定时长→系统自动计算所需字数](#3-用户指定时长自动计算)
4. [深度等级与时长的关系矩阵](#4-深度等级与时长关系矩阵)
5. [超出单次 TTS 限制的自动分段逻辑](#5-自动分段逻辑)
6. [用户端进度反馈机制](#6-用户端进度反馈)
7. [整体架构流程图](#7-整体架构流程图)
8. [实施优先级](#8-实施优先级)
9. [附录：数学公式与伪代码实现](#9-附录)

---

## 1. 设计目标与核心原则

### 1.1 设计目标

> **一句话定义**：用户说「我要 X 分钟的解读」，系统自动算出要写多少字、用什么深度、分几段、每段讲什么，全程不需要用户操心。

| 目标 | 说明 | 验收标准 |
|------|------|---------|
| **精确匹配** | 实际音频时长与用户指定时长误差 ≤ ±10% | 用户指定 10min，输出 9:00~11:00 |
| **自动决策** | 用户只输时长，系统自动选深度/分段数/语速 | 无需用户额外参数 |
| **平滑体验** | 超长内容自动分片，用户看到进度反馈 | 「正在生成第 3/5 段...」 |
| **年龄自适应** | 不同年龄段的语速/停顿/结构自动适配 | toddler 5min ≠ adult 5min |

### 1.2 核心原则

```text
1. 时长是输入，不是输出
   ── 用户指定时长 → 系统反推内容量（字数）

2. 语速是动态系数，不是固定值
   ── 年龄段、场景、内容深度共同决定朗读速度

3. 分段是手段，不是目的
   ── 分段为了突破 TTS 限制，用户体验上保持「一个音频」

4. 进度反馈是必要基础设施
   ── 超 2 分钟的任务必须给进度反馈，否则用户以为卡住了
```

---

## 2. 字数→时长映射表

### 2.1 核心公式

```
实际时长(秒) = (脚本字数 × 朗读膨胀系数) / 朗读速度(字/秒)
```

其中：
- **脚本字数** = LLM 生成的文本字数（含标点、段落标记）
- **朗读膨胀系数** = 1 + 停顿占比 + 语气转换占比（因年龄/场景而异）
- **朗读速度** = 纯文本朗读速度（字/分钟），不含停顿

### 2.2 七级年龄段语速系数表

| age_group | 名称 | 纯朗读速度 | 膨胀系数 | 有效速度 | 句间停顿 | 段落间隔 |
|-----------|------|-----------|---------|---------|---------|---------|
| `toddler` | 婴幼儿(0-3) | 160 字/min | 1.60 | **100 字/min** | 800ms | 1500ms |
| `preschool` | 学龄前(3-6) | 180 字/min | 1.50 | **120 字/min** | 600ms | 1200ms |
| `primary_lower` | 小学低年级(6-9) | 200 字/min | 1.40 | **143 字/min** | 500ms | 1000ms |
| `primary_upper` | 小学高年级(9-12) | 220 字/min | 1.35 | **163 字/min** | 450ms | 800ms |
| `middle_school` | 初中(12-15) | 240 字/min | 1.30 | **185 字/min** | 400ms | 700ms |
| `high_school` | 高中(15-18) | 250 字/min | 1.25 | **200 字/min** | 350ms | 600ms |
| `adult` | 成人(18+) | 260 字/min | 1.20 | **217 字/min** | 300ms | 500ms |

**说明**：
- 「纯朗读速度」= 连续朗读不含停顿的速度
- 「膨胀系数」= 停顿、换气、语气转换、段落过渡造成的时间损耗比例
- 「有效速度」= 用户感知的实际播报速度 = 纯速度 / 膨胀系数

### 2.3 场景语速调节系数

| 场景 | 场景系数 | 说明 | 适用公式 |
|------|---------|------|---------|
| `commute` 通勤 | ×1.00 | 正常语速，信息密度中 | baseline |
| `running` 跑步 | ×1.15 | 略快，节奏感强，信息更密 | baseline × 1.15 |
| `bedtime` 睡前 | ×0.80 | 放缓，语气舒缓 | baseline × 0.80 |
| `parent_child` 亲子 | ×0.85 | 略慢，间隙更大，互动停顿 | baseline × 0.85 |
| `deep_learning` 深度学习 | ×0.90 | 略慢，便于即时理解 | baseline × 0.90 |
| `lunch_break` 午休碎片 | ×1.10 | 略快，轻量精华 | baseline × 1.10 |

### 2.4 综合语速计算公式

```python
def effective_speed(age_group: str, scene: str) -> float:
    """返回有效速度 (字/分钟)"""
    base_speed = AGE_SPEED_MAP[age_group]       # 纯朗读速度
    expansion = AGE_EXPANSION_MAP[age_group]     # 膨胀系数
    scene_factor = SCENE_FACTOR_MAP.get(scene, 1.0)
    
    # 有效速度 = (纯速度 / 膨胀系数) × 场景系数
    return (base_speed / expansion) * scene_factor
```

### 2.5 完整映射表（字数→时长查表）

以下为预计算查表，可直接用于快速估算：

#### 成人(adult) 各场景

| 脚本字数 | commute | running | bedtime | parent_child | deep_learning | lunch_break |
|---------|---------|---------|---------|-------------|--------------|------------|
| 100 字 | 0:28 | 0:24 | 0:35 | 0:33 | 0:31 | 0:25 |
| 300 字 | 1:23 | 1:12 | 1:44 | 1:38 | 1:33 | 1:15 |
| 500 字 | 2:18 | 2:00 | 2:53 | 2:43 | 2:34 | 2:05 |
| 800 字 | 3:41 | 3:12 | 4:36 | 4:20 | 4:06 | 3:21 |
| 1000 字 | 4:36 | 4:00 | 5:45 | 5:25 | 5:08 | 4:11 |
| 1500 字 | 6:54 | 6:00 | 8:38 | 8:08 | 7:42 | 6:16 |
| 2000 字 | 9:12 | 8:00 | 11:30 | 10:50 | 10:16 | 8:22 |
| 2500 字 | 11:30 | 10:00 | 14:23 | 13:33 | 12:50 | 10:27 |
| 3000 字 | 13:48 | 12:00 | 17:15 | 16:15 | 15:24 | 12:33 |
| 4000 字 | 18:24 | 16:00 | 23:00 | 21:40 | 20:32 | 16:44 |
| 5000 字 | 23:00 | 20:00 | 28:45 | 27:05 | 25:40 | 20:55 |

#### 学前(preschool) 各场景

| 脚本字数 | commute | bedtime | parent_child |
|---------|---------|---------|-------------|
| 100 字 | 0:50 | 1:03 | 0:59 |
| 200 字 | 1:40 | 2:05 | 1:58 |
| 300 字 | 2:30 | 3:08 | 2:57 |
| 500 字 | 4:10 | 5:13 | 4:55 |
| 800 字 | 6:40 | 8:20 | 7:52 |
| 1000 字 | 8:20 | 10:25 | 9:50 |

#### 小学低年级(primary_lower) 各场景

| 脚本字数 | commute | bedtime | parent_child |
|---------|---------|---------|-------------|
| 100 字 | 0:42 | 0:52 | 0:49 |
| 300 字 | 2:06 | 2:37 | 2:28 |
| 500 字 | 3:30 | 4:22 | 4:07 |
| 800 字 | 5:36 | 6:59 | 6:35 |
| 1000 字 | 7:00 | 8:44 | 8:14 |
| 1200 字 | 8:24 | 10:29 | 9:53 |

### 2.6 语速调节（用户可覆盖）

当用户指定 `speed=slow|normal|fast` 时，在综合速度上再乘调节系数：

| speed 级别 | 系数 | 说明 |
|-----------|------|------|
| `slow` | ×0.80 | 慢速朗读 |
| `normal` | ×1.00 | 标准（按上述映射表） |
| `fast` | ×1.15 | 快速朗读 |

---

## 3. 用户指定时长→系统自动计算所需字数

### 3.1 核心算法

当用户说「我要 X 分钟」时，系统执行以下判断链路：

```
用户指定时长 T (分钟)
  │
  ├── 场景 scene (影响语速系数)
  ├── 年龄段 age_group (影响有效速度)
  └── 已有的深度或自动推导 depth
       │
       ▼
  Step 1: 计算有效速度 V = effective_speed(age_group, scene)
  Step 2: 计算目标总字数 W = V × T
  Step 3: 预留缓冲：开场音乐(5s) + 结尾留白(3s) + 段落间隙
          W_adj = (T × 60 - 保留时间) × V / 60
  Step 4: 根据 W_adj 匹配最佳深度
  Step 5: 生成脚本时按 W_adj 控制字数上限
```

### 3.2 时长→字数速算表（成人·通勤场景）

| 用户指定时长 | 可用字数 | 匹配深度 | 分段数 |
|-------------|---------|---------|-------|
| 3 分钟 | ≤500 字 | quick | 1 段 |
| 5 分钟 | 500~900 字 | quick/standard | 1 段 |
| 8 分钟 | 900~1500 字 | standard | 1~2 段 |
| 10 分钟 | 1500~1900 字 | standard/deep | 2 段 |
| 15 分钟 | 1900~2900 字 | deep | 2~3 段 |
| 20 分钟 | 2900~3900 字 | deep/full | 3~4 段 |
| 25 分钟 | 3900~4900 字 | full | 4~5 段 |
| 30 分钟 | 4900~5900 字 | full | 5~6 段 |

### 3.3 智能深度推导逻辑

当用户指定时长但未指定深度时，自动匹配：

```python
def infer_depth_from_duration(T: float, age_group: str) -> str:
    """根据时长和年龄段推断最佳深度"""
    
    # 各年龄段的时长阈值 (分钟)
    THRESHOLDS = {
        "toddler":       {"quick": 3,  "standard": 5,  "max": 5},
        "preschool":     {"quick": 3,  "standard": 6,  "max": 8},
        "primary_lower": {"quick": 4,  "standard": 8,  "deep": 12, "max": 12},
        "primary_upper": {"quick": 4,  "standard": 10, "deep": 15, "max": 15},
        "middle_school": {"quick": 4,  "standard": 10, "deep": 18, "full": 25},
        "high_school":   {"quick": 4,  "standard": 10, "deep": 20, "full": 30},
        "adult":         {"quick": 5,  "standard": 10, "deep": 20, "full": 30},
    }
    
    thresholds = THRESHOLDS.get(age_group, THRESHOLDS["adult"])
    max_dur = thresholds.pop("max", 30)
    
    # 超过最大时长报警
    if T > max_dur:
        return ("full", True)  # depth, over_limit
    
    # 时长→深度匹配
    T = T  # 实际分钟数
    if T <= thresholds["quick"]:
        return ("quick", False)
    elif T <= thresholds["standard"]:
        return ("standard", False)
    elif T <= thresholds.get("deep", 20):
        return ("deep", False)
    else:
        return ("full", False)
```

### 3.4 时长精度控制（自稳算法）

脚本生成后需要进行时长校验与修正：

```python
class DurationController:
    """时长控制器：反推字数 + 校验 + 修正"""
    
    def __init__(self, target_minutes: float, age_group: str, scene: str):
        self.target_seconds = target_minutes * 60
        self.speed = effective_speed(age_group, scene)
        self.tolerance = 0.10  # ±10% 容许误差
    
    def calc_target_word_count(self) -> int:
        """计算所需字数"""
        reserved_seconds = 10  # 开场+结尾保留时间
        available = self.target_seconds - reserved_seconds
        word_count = int(available / 60 * self.speed)
        # 向下取整，宁短毋长
        return (word_count // 100) * 100
    
    def validate(self, script: str, segments: list) -> tuple[bool, float]:
        """校验脚本时长是否在目标范围内"""
        actual = self.estimate_duration(len(script))
        deviation = abs(actual - self.target_seconds) / self.target_seconds
        
        if deviation <= self.tolerance:
            return (True, actual)
        else:
            return (False, actual)
    
    def estimate_duration(self, char_count: int) -> float:
        """预估时长（秒）"""
        return (char_count / self.speed) * 60 + 10  # +10s 保留
    
    def generate_correction_prompt(self, 
                                    script: str, 
                                    actual_word_count: int) -> str:
        """当校验不通过时，生成修正指令给 LLM"""
        target = self.calc_target_word_count()
        diff = actual_word_count - target
        
        if abs(diff) / target < 0.05:
            # 5% 以内，通过后处理变速微调
            return f"adjust_speed:{1.0 + diff/target}"
        elif diff > 0:
            # 超长：要求 LLM 精简到 {target} 字左右
            return f"trim_to:{target}"
        else:
            # 不足：要求 LLM 扩充到 {target} 字左右
            return f"expand_to:{target}"
```

### 3.5 完整决策树

```
用户说「帮我解读《XXX》，10分钟」
  │
  ▼
┌─────────────────────────────────────┐
│ 是否显式指定了深度？                │
│  ├─ 是 → 使用指定深度，按时长约束字数  │
│  └─ 否 → 用时长推断深度               │
│          T=10 → standard (成人)       │
└──────────────────┬──────────────────┘
                   ▼
┌─────────────────────────────────────┐
│ 计算目标字数                          │
│ age=adult, scene=commute            │
│ V = 260/1.2 = 217 字/min           │
│ W = 217 × 9.8 = 2127 字            │
│ (预留 10s 开场结尾, 实际可用 9.8min) │
└──────────────────┬──────────────────┘
                   ▼
┌─────────────────────────────────────┐
│ LLM 生成脚本，字数控制在 2100±200     │
└──────────────────┬──────────────────┘
                   ▼
┌─────────────────────────────────────┐
│ 时长校验                              │
│ 实际字数 2150 → 预估 9.9min          │
│ 目标 10min, 偏差 -1% ✅              │
└──────────────────┬──────────────────┘
                   ▼
┌─────────────────────────────────────┐
│ TTS 分段生成 + 拼接 → 输出           │
│ 最终时长: 10:12 (偏差 +2%) ✅        │
└─────────────────────────────────────┘
```

---

## 4. 深度等级与时长的关系矩阵

### 4.1 四级深度 × 各年龄段的时长-字数矩阵

#### 矩阵 A: quick（速览版）

| age_group | 目标时长 | 字数范围 | 段数 | 内容结构 |
|-----------|---------|---------|------|---------|
| toddler | 1~3 min | 80~200 字 | 1 | 韵律+故事梗概+晚安语 |
| preschool | 2~4 min | 150~350 字 | 1 | 故事梗概+道理+互动 |
| primary_lower | 3~5 min | 300~500 字 | 1 | 核心事实+1案例+启发 |
| primary_upper | 3~5 min | 400~600 字 | 1 | 结论先行+论据+行动 |
| middle_school | 3~5 min | 500~700 字 | 1 | 观点速览+1案例 |
| high_school | 3~5 min | 600~800 字 | 1 | 论点概览+批判点 |
| adult | 3~5 min | 500~900 字 | 1 | 核心结论+1案例 |

#### 矩阵 B: standard（标准版 — 默认）

| age_group | 目标时长 | 字数范围 | 段数 | 内容结构 |
|-----------|---------|---------|------|---------|
| toddler | — | — | — | 不分深度，只有一版 |
| preschool | — | — | — | 不分深度，只有一版 |
| primary_lower | 6~10 min | 600~1000 字 | 1~2 | 开场+3知识点+故事+思考 |
| primary_upper | 7~12 min | 800~1400 字 | 1~2 | 引入+3观点+案例+拓展 |
| middle_school | 8~12 min | 1000~1600 字 | 1~2 | 痛点+3~4观点+现实案例 |
| high_school | 8~12 min | 1200~1800 字 | 2 | 框架+3~4深度观点+延伸 |
| adult | 7~10 min | 900~1500 字 | 1~2 | 开场+3~4观点+金句+总结 |

#### 矩阵 C: deep（深度解读）

| age_group | 目标时长 | 字数范围 | 段数 | 内容结构 |
|-----------|---------|---------|------|---------|
| toddler | — | — | — | 不支持 |
| preschool | — | — | — | 不支持 |
| primary_lower | 8~12 min | 800~1200 字 | 2 | 主题探究+批判视角(浅) |
| primary_upper | 10~15 min | 1200~1800 字 | 2~3 | 逻辑串联+多案例+关联 |
| middle_school | 12~18 min | 1600~2400 字 | 2~3 | 辩证分析+多因多果+现实 |
| high_school | 15~20 min | 2400~3000 字 | 3 | 学术视角+理论框架+批判 |
| adult | 12~20 min | 1800~3200 字 | 2~3 | 系统精讲+论据链+对比+批判+行动 |

#### 矩阵 D: full（全书精讲）

| age_group | 目标时长 | 字数范围 | 段数 | 内容结构 |
|-----------|---------|---------|------|---------|
| toddler~primary_lower | — | — | — | 不支持 |
| primary_upper | — | — | — | 不支持 |
| middle_school | 15~25 min | 2000~3500 字 | 3~4 | 专题研究+跨章整合 |
| high_school | 20~30 min | 3200~4800 字 | 4~5 | 全书透析+多视角+扩展 |
| adult | 20~30 min | 3200~5000 字 | 4~6 | 逐章精讲+对比+扩展+行动 |

### 4.2 深度选择与时长约束联动规则

```
深度等级定义了内容结构（几个观点，有没有对比，有没有批判）
时长约束定义了总字数上限
两者在生成阶段联动：

1. 用户指定深度 + 时长 → depth决定结构，duration约束字数
   - 如 deep 但只给 8 分钟 → 结构保持 deep（有对比+批判），但观点数减少
   - 如 quick 但给 20 分钟 → 升维到 standard，或用 quick 结构加长

2. 用户只指定时长 → duration推断depth + 计算字数

3. 用户只指定深度 → depth决定字数范围 + 时长自动推定（告知用户）
```

### 4.3 深度↔时长↔字数三角关系图（成人场景）

```mermaid
graph TD
    subgraph "quick (3-5 min)"
        Q1[3 min] --> QW1[500字]
        Q2[4 min] --> QW2[650字]
        Q3[5 min] --> QW3[900字]
    end
    
    subgraph "standard (7-10 min)"
        S1[7 min] --> SW1[1100字]
        S2[8 min] --> SW2[1300字]
        S3[10 min] --> SW3[1700字]
    end
    
    subgraph "deep (12-20 min)"
        D1[12 min] --> DW1[2000字]
        D2[15 min] --> DW2[2600字]
        D3[20 min] --> DW3[3500字]
    end
    
    subgraph "full (20-30 min)"
        F1[20 min] --> FW1[3500字]
        F2[25 min] --> FW2[4400字]
        F3[30 min] --> FW3[5300字]
    end
```

---

## 5. 自动分段逻辑

### 5.1 分段触发条件

当以下任一条件触发时，系统自动进入分段模式：

| 条件 | 阈值 | 说明 |
|------|------|------|
| **TTS 引擎字符限制** | 不同引擎不同 | edge-tts: 不限(但建议 ≤500 字/段) |
| | | OpenAI TTS: 4096 字符/请求 |
| | | ElevenLabs: 5000 字符/请求 |
| **用户指定时长** | >15 min | 超长内容自然需分段 |
| **深度等级** | deep / full | 内容复杂度高，天然分段 |
| **内容结构** | 自然断点 | 每个核心观点为一个独立段 |

### 5.2 TTS 引擎字符限制表

| TTS 引擎 | 单次请求限制 | 推荐分段字数 | 备注 |
|----------|------------|-------------|------|
| edge-tts | 不限 | ≤800 字 | 实际测试 1000 字以上偶发截断 |
| OpenAI TTS (tts-1) | 4096 字符 | ≤600 字 | 字符含标点和空格 |
| OpenAI TTS (tts-1-hd) | 4096 字符 | ≤600 字 | 同上 |
| Azure TTS | 不限(SSML) | ≤1000 字 | SSML 格式需额外处理 |
| ElevenLabs | 5000 字符 | ≤800 字 | 视模型不同 |
| 火山引擎 TTS | 1000 字符 | ≤500 字 | 限制最严格 |

### 5.3 分段算法

#### 智能断点检测

分段并非简单按字数均分，而是优先寻找**自然断点**：

```python
def find_segment_boundaries(script: str, max_chars: int = 800) -> list[int]:
    """
    寻找脚本中的自然断点位置
    返回每个分段的结束位置（字符索引）
    """
    # 自然断点优先级（由高到低）：
    # 1. 深度等级标记: 「---」「---——」等章节分隔线
    # 2. 章节标题: 「# 」「## 」等 markdown 标题
    # 3. 角色标记: 「[开场]」「[观点1]」「[总结]」等
    # 4. 大段末尾: 句号+换行
    # 5. 段落末尾: 换行
    # 6. 句末: 句号/问号/感叹号
    # 7. 强制拆分: 超过 max_chars 的最后一个句号
    
    priorities = [
        (r'---{3,}', 1),           # 分隔线
        (r'#+\s', 2),              # 标题
        (r'\[.+?\]', 3),           # 角色标记
        (r'[。！？][\n]', 4),      # 句末+换行
        (r'[\n]', 5),              # 换行
        (r'[。！？]', 6),           # 句末
    ]
    
    boundaries = []
    last_pos = 0
    
    while last_pos < len(script):
        if len(script) - last_pos <= max_chars:
            break  # 剩余长度在限制内，不分
        
        # 在 [last_pos, last_pos + max_chars] 范围内查找最佳断点
        search_end = min(last_pos + max_chars, len(script))
        segment = script[last_pos:search_end]
        
        best_break = -1
        best_priority = 999
        
        for pattern, priority in priorities:
            import re
            matches = list(re.finditer(pattern, segment))
            if matches:
                # 取最后一个匹配
                match = matches[-1]
                break_pos = last_pos + match.end()
                if break_pos - last_pos <= max_chars and priority < best_priority:
                    best_break = break_pos
                    best_priority = priority
                    if priority <= 3:
                        break  # 高优匹配到即可
        
        if best_break == -1:
            # 强制：在 max_chars 位置拆分
            best_break = last_pos + max_chars
        
        boundaries.append(best_break)
        last_pos = best_break
    
    return boundaries
```

#### 音频拼接策略

每段独立生成 MP3 后，按以下策略拼接：

```python
def concat_audio_segments(segments: list[bytes], 
                          gap_ms: int = 400,
                          cross_fade_ms: int = 50) -> bytes:
    """
    多段音频拼接
    - gap_ms: 段落间静音间隔（因年龄段不同）
    - cross_fade_ms: 交叉淡入淡出，消除毛刺
    """
    from pydub import AudioSegment
    
    result = AudioSegment.empty()
    
    for i, seg_bytes in enumerate(segments):
        audio = AudioSegment.from_mp3(BytesIO(seg_bytes))
        
        if i > 0:
            # 前一段淡出 + 间隙 + 本段淡入
            result = result.fade_out(cross_fade_ms)
            result += AudioSegment.silent(duration=gap_ms)
        
        result += audio
    
    return result.export(format="mp3", bitrate="192k").read()
```

### 5.4 分段模式

根据内容长度和深度，有三种分段模式：

#### 模式 A: 单段（无需分段）

```json
{
  "mode": "single",
  "segments": [
    {"id": 1, "label": "全文", "chars": 800, "tts_chunks": [{"chars": 800}]}
  ],
  "segments_count": 1,
  "total_chars": 800
}
```

#### 模式 B: 按内容结构分段（deep/full 深度自然分段）

```json
{
  "mode": "structural",
  "segments": [
    {"id": 1, "label": "开场导入", "chars": 150, "tts_chunks": [{"chars": 150}]},
    {"id": 2, "label": "核心观点一", "chars": 650, "tts_chunks": [{"chars": 650}]},
    {"id": 3, "label": "核心观点二", "chars": 700, "tts_chunks": [{"chars": 700}]},
    {"id": 4, "label": "观点三+对比分析", "chars": 800, "tts_chunks": [{"chars": 800}]},
    {"id": 5, "label": "总结与行动", "chars": 350, "tts_chunks": [{"chars": 350}]}
  ],
  "segments_count": 5,
  "total_chars": 2650
}
```

#### 模式 C: 超长脚本 → TTS 截断分裂

```json
{
  "mode": "tts_split",
  "segments": [
    {
      "id": 1,
      "label": "开场导入",
      "chars": 150,
      "tts_chunks": [{"chars": 150}]  // 一个 segment 一个 tts_chunk
    },
    {
      "id": 2,
      "label": "核心观点一（上）",
      "chars": 950,
      "tts_chunks": [{"chars": 500}, {"chars": 450}]  // 一个 segment 拆成多个 tts_chunk
    }
  ]
}
```

### 5.5 分段参数速查

| age_group | 推荐段长 | 段落间隙 | 交叉淡入淡出 | 最大分段数 |
|-----------|---------|---------|------------|----------|
| toddler | 150~200 字 | 800ms | 100ms | 3 |
| preschool | 250~400 字 | 600ms | 80ms | 4 |
| primary_lower | 300~500 字 | 500ms | 60ms | 5 |
| primary_upper | 400~600 字 | 450ms | 50ms | 6 |
| middle_school | 500~700 字 | 400ms | 50ms | 8 |
| high_school | 500~800 字 | 350ms | 50ms | 10 |
| adult | 600~800 字 | 300ms | 50ms | 10 |

---

## 6. 用户端进度反馈机制

### 6.1 反馈触发条件

```python
# 条件：预计总耗时 > 120 秒 或 分段数 > 1
NEED_FEEDBACK = (estimated_total_seconds > 120) or (segment_count > 1)
```

### 6.2 进度反馈格式

#### 阶段一：脚本生成进度（LLM 阶段）

```text
📖 正在精读《原子习惯》...
   ─ 读取书籍全文 ✓
   ─ 分析章节结构 ✓
   ─ 提取核心观点 ████░░░░ 60%
   ─ 生成解读脚本...
```

#### 阶段二：TTS 合成进度（耗时主要阶段）

```text
🎧 正在生成音频...
   ████████████░░░░░░░░ 3/5 段完成
   ─ 段 1: 开场导入 ✅
   ─ 段 2: 核心观点一 ✅
   ─ 段 3: 观点二+对比分析 🔄 (约 15 秒)
   ─ 段 4: 观点三+交叉分析 ⏳
   ─ 段 5: 总结与行动 ⏳
```

#### 阶段三：后处理进度

```text
🔊 音频后期处理中...
   ─ 段落拼接 ✓
   ─ 音量统一 ✓
   ─ 背景音乐叠加 🔄
```

### 6.3 消息模板

```python
class ProgressMessenger:
    """向用户推送进度消息"""
    
    def __init__(self, segments_count: int, age_group: str, scene: str):
        self.total = segments_count
        self.age_group = age_group
        self.scene = scene
        self.completed = 0
        self.segment_labels = []
    
    def on_script_generated(self, word_count: int, depth: str, estimated_min: float):
        """脚本生成完成时"""
        return (
            f"📖 解读脚本已生成\n"
            f"   ├─ 深度: {depth}\n"
            f"   ├─ 字数: {word_count}\n"
            f"   ├─ 预估时长: {estimated_min:.0f} 分钟\n"
            f"   └─ 分段: {self.total} 段\n\n"
            f"🎧 正在生成音频..."
        )
    
    def on_segment_complete(self, segment_id: int, label: str):
        """每段 TTS 完成时"""
        self.completed = segment_id
        progress = int(self.completed / self.total * 20)
        bar = "█" * progress + "░" * (20 - progress)
        
        return (
            f"🎧 正在生成音频... [{self.completed}/{self.total}]\n"
            f"   {bar} {int(self.completed/self.total*100)}%\n"
            f"   ├─ {' ✅ '.join(self.segment_labels[:self.completed-1])}\n"
            f"   └─ {label} 🔄 即将完成..."
        )
    
    def on_segment_failed(self, segment_id: int, error: str):
        """某段 TTS 失败时"""
        return (
            f"⚠️ 第 {segment_id} 段合成失败\n"
            f"   原因: {error}\n"
            f"   正在重试... (第 2/3 次)"
        )
    
    def on_audio_ready(self, final_path: str, actual_duration: str):
        """全部完成时"""
        return (
            f"✅ 书籍解读已就绪！\n"
            f"   ├─ 实际时长: {actual_duration}\n"
            f"   ├─ 分段数: {self.total}\n"
            f"   ├─ 语音: {self.age_group} 适配\n"
            f"   └─ 场景: {self.scene}\n\n"
            f"📎 [音频文件]({final_path})"
        )
```

### 6.4 用户感知的完整流程

```text
👤 帮我解读《原子习惯》，15分钟

⏳（2秒后）
🤖 📖 正在搜索并精读《原子习惯》...
    查找书籍来源... ✓
    获取全文内容... ✓
    分析章节结构... ✓

⏳（5秒后）
🤖 📖 解读脚本已生成
    ├─ 深度: deep
    ├─ 字数: 2,400 字
    ├─ 预估时长: 14.5 分钟
    └─ 分段: 4 段
    
    🎧 正在生成音频...

⏳（+8秒后）
🤖 🎧 正在合成 [2/4] ...
    █████████░░░░░░░░░░░ 50%
    ├─ 段 1: 问题引入 ✅
    └─ 段 2: 习惯的四大定律 🔄

⏳（+10秒后）
🤖 🎧 正在合成 [3/4] ...
    ███████████████░░░░░ 75%
    ├─ 段 1: 问题引入 ✅
    ├─ 段 2: 习惯的四大定律 ✅
    └─ 段 3: 身份与习惯 🔄

⏳（+5秒后）
🤖 🎧 音频后期处理中...
    ├─ 段落拼接 ✓
    ├─ 响度统一 ✓
    └─ 背景音乐叠加 🔄

⏳（+3秒后）
🤖 ✅ 您的《原子习惯》深度解读已就绪！
    ├─ 实际时长: 14:52
    ├─ 分段数: 4
    ├─ 语音: Xiaoxiao (成人适配)
    └─ 场景: 通勤听
    
    📎 [音频文件: atomic_habits_deep_20260730.mp3]
    📄 [解读文稿: atomic_habits_script.md]
```

---

## 7. 整体架构流程图

### 7.1 流程总图

```mermaid
flowchart TD
    A["👤 用户输入<br>『帮我解读《XXX》，15分钟』"] --> B["意图解析层"]
    
    B --> C{"时长指定模式"}
    C -->|"显式指定 T"| D["时长控制引擎<br>T = 15 min"]
    C -->|"未指定时长"| E["深度默认时长<br>按 depth 查表"]
    
    D --> F{"同时指定了 depth?"}
    F -->|"是"| G["双约束模式<br>depth 定结构 + T 定字数"]
    F -->|"否"| H["时长推深度<br>infer_depth(T, age)"]
    
    E --> I["深度定字数<br>查 深度×时长 矩阵"]
    H --> J["反算目标字数<br>W = V_eff × T"]
    G --> J
    
    J --> K["Prompt 生成<br>含字数约束指令"]
    K --> L["LLM 脚本生成<br>字数控制在 target ±10%"]
    L --> M{"时长校验"}
    M -->|"通过"| N["分段决策"]
    M -->|"偏差 >10%"| O{"偏差方向"}
    O -->|"超长"| P["LLM 精简<br>裁剪到目标字数"]
    O -->|"不足"| Q["LLM 扩充<br>补充素材到目标字数"]
    P --> L
    Q --> L
    
    N --> R{"需要分段?"}
    R -->|"否"| S["单段 TTS 合成"]
    R -->|"是"| T["智能断点检测<br>自然断点分片"]
    
    T --> U["TTS 队列生成<br>并发生成每段"]
    U --> V["用户进度反馈<br>『正在生成第 3/5 段...』"]
    V --> W{"全部完成?"}
    W -->|"否"| U
    W -->|"是"| X["音频拼接<br>concat + cross-fade"]
    
    S --> Y["音频后处理<br>loudnorm + BGM"]
    X --> Y
    
    Y --> Z["最终时长校验<br>输出实际时长"]
    Z --> AA["分发交付<br>MP3 + 文稿"]

    style D fill:#4a90d9,color:#fff
    style H fill:#4a90d9,color:#fff
    style J fill:#7b68ee,color:#fff
    style M fill:#e8a838,color:#fff
    style V fill:#e85a5a,color:#fff
    style Z fill:#5cb85c,color:#fff
```

### 7.2 子系统架构

```mermaid
flowchart LR
    subgraph "时长控制引擎 (Duration Engine)"
        DE1["时长→深度推断器<br>infer_depth(duration, age)"]
        DE2["语速计算器<br>calc_speed(age, scene, speed)"]
        DE3["字数目标计算器<br>calc_word_target(duration, speed)"]
        DE4["校验与修正器<br>validate_and_correct()"]
    end
    
    subgraph "分段管理器 (Segment Manager)"
        SM1["断点检测器<br>find_boundaries(script, max_chars)"]
        SM2["分段配置器<br>segment_config(age, engine, depth)"]
        SM3["TTS 队列调度器<br>schedule_tts(segments)"]
        SM4["进度推送器<br>progress_messenger()"]
    end
    
    subgraph "TTS 引擎层"
        TTS1["edge-tts adapter"]
        TTS2["OpenAI TTS adapter"]
        TTS3["Azure TTS adapter"]
    end
    
    subgraph "后处理层"
        PP1["音频拼接器"]
        PP2["响度标准化"]
        PP3["背景音乐混合"]
    end
    
    Input["用户请求"] -->|"duration=T, age=?, scene=?"| DE1
    DE1 --> DE2
    DE2 --> DE3
    DE3 -->|"target_words=N"| Prompt["Prompt 生成器"]
    Prompt --> LLM["LLM 脚本生成"]
    LLM --> DE4
    DE4 -->|"修正指令"| LLM
    DE4 -->|"通过"| SM1
    SM1 --> SM2
    SM2 --> SM3
    SM3 -->|"段 1"| TTS1
    SM3 -->|"段 2"| TTS2
    SM3 -->|"段 N"| TTS1
    SM3 --- SM4
    SM4 -->|"进度消息"| User["用户"]
    TTS1 --> PP1
    TTS2 --> PP1
    TTS3 --> PP1
    PP1 --> PP2 --> PP3 --> Output["最终 MP3"]
```

### 7.3 数据流

```text
                    ┌──────────────────────┐
                    │  用户输入参数          │
                    │  {duration, age,      │
                    │   scene, depth?,      │
                    │   voice?, speed?}     │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │  DurationConfig       │
                    │  {                    │
                    │    target_min: 15,    │
                    │    age_group: adult,  │
                    │    scene: commute,    │
                    │    inferred_depth:    │
                    │      "deep",          │
                    │    target_words: 2600,│
                    │    tolerance: 0.10    │
                    │  }                    │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │  ScriptGeneration     │
                    │  Context              │
                    │  {                    │
                    │    prompt_template,   │
                    │    word_limit: 2600,  │
                    │    depth: "deep",     │
                    │    book_content,      │
                    │    ...                │
                    │  }                    │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │  GeneratedScript      │
                    │  {                    │
                    │    full_text: "...",  │
                    │    word_count: 2480,  │
                    │    segments: [        │
                    │      {label, text,    │
                    │       chars,          │
                    │       tts_chunks},    │
                    │      ...              │
                    │    ],                 │
                    │    estimated_dur: 14.3│
                    │  }                    │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │  AudioOutput          │
                    │  {                    │
                    │    mp3_bytes,         │
                    │    actual_duration:   │
                    │      "14:52",         │
                    │    segment_count: 4,  │
                    │    engine: "edge-tts" │
                    │  }                    │
                    └──────────────────────┘
```

---

## 8. 实施优先级

### 8.1 分期实施路线图

| 阶段 | 编号 | 内容 | 预估工作量 | 依赖 | 交付物 |
|------|------|------|-----------|------|-------|
| **P0** | 0.1 | 语速系数表配置化（config.yaml 新增 `duration_control` 节） | 0.5天 | — | config 更新 |
| **P0** | 0.2 | 核心时长计算函数 `DurationController` | 0.5天 | 0.1 | Python 类 |
| **P0** | 0.3 | 智能深度推导 `infer_depth_from_duration()` | 0.3天 | 0.2 | Python 函数 |
| **P1** | 1.1 | Prompt 模板增加字数约束指令（4 个模板各 +1 行） | 0.3天 | — | 模板更新 |
| **P1** | 1.2 | 时长校验+自动修正循环（LLM 精/扩） | 1天 | 0.2, 1.1 | 修正器 |
| **P1** | 1.3 | 智能断点检测 `find_segment_boundaries()` | 0.5天 | — | 分段函数 |
| **P2** | 2.1 | TTS 队列调度器 + 并发生成 | 1天 | 1.3 | 调度器 |
| **P2** | 2.2 | 音频拼接器（多段→单 MP3） | 0.5天 | 2.1 | 拼接器 |
| **P2** | 2.3 | 进度推送消息模板（Hermes 消息格式） | 0.3天 | — | 消息模板 |
| **P3** | 3.1 | 异常处理：TTS 失败重试 + 段重生成 | 0.5天 | 2.1 | 重试逻辑 |
| **P3** | 3.2 | 用户指定时长覆盖深度时的不兼容处理 | 0.3天 | 0.3 | 冲突处理 |
| **P3** | 3.3 | 集成到主流程（script/main.py 编排） | 1天 | P0-P2 | 完整链路 |
| **P4** | 4.1 | 测试用例：各年龄段 × 各时长 × 各深度 × 各场景 | 1.5天 | P0-P3 | 测试套件 |
| **P4** | 4.2 | 边界测试：3min/30min/1min（超出范围） | 0.5天 | 4.1 | 边界用例 |
| **P4** | 4.3 | 性能测试：大字数(5000+) 音频拼接效率 | 0.5天 | 4.1 | 性能报告 |

### 8.2 依赖关系图

```text
P0.1 (语速配置化)
  ├── P0.2 (时长计算)
  │     ├── P0.3 (深度推断)
  │     ├── P1.2 (时长校验修正)
  │     └── P3.2 (冲突处理)
  │
P1.1 (模板字数约束)
  └── P1.2 (时长校验修正)
        │
        └── P2.1 (TTS 队列调度)
              ├── P2.2 (音频拼接)
              └── P3.1 (重试逻辑)
                    │
                    └── P3.3 (主流程集成)
                          │
                          └── P4 (测试 + 边界 + 性能)
```

### 8.3 各阶段风险与缓解

| 阶段 | 风险 | 概率 | 缓解措施 |
|------|------|------|---------|
| P0 | 语速系数不够精确，偏差 >10% | 中 | 先以理论值上线，后续加入实测校准 + A/B 测试 |
| P1 | LLM 无法精确控制字数（偏差大） | 高 | ① prompt 强调字数上限 ② 后处理校验，偏差 <5% 通过变速微调，>5% 回流 LLM |
| P2 | edge-tts 超长文本截断 | 中 | ① 推荐段长 ≤800 字 ② 加入后验检测（时长 vs 字数倒推） |
| P2 | 多段拼接后音质下降 | 低 | ① cross-fade 消除毛刺 ② loudnorm 统一响度 |
| P2 | 并发 TTS 请求过多 | 低 | 队列并发数 ≤3，避免 API 限流 |
| P3 | 深度与时长冲突（如 deep 但 3min） | 低 | 自动降级深度 + 提示用户 |
| P4 | 30 分钟超长内容拼接内存不足 | 低 | 流式处理，不整体加载到内存 |

### 8.4 验收标准

| 编号 | 验收条件 | 对应阶段 | 检验方式 |
|------|---------|---------|---------|
| AC-1 | 用户指定 10min → 系统输出 9:00~11:00 | P0-P1 | 自动化测试 |
| AC-2 | 用户指定 5min 但 depth=deep → 自动降级为 standard + 提示 | P3.2 | 手动测试 |
| AC-3 | 脚本生成 3000 字 → 自动分为 ≥3 段 | P2.1 | 自动化测试 |
| AC-4 | 生成过程显示「正在生成第 3/5 段...」 | P2.3 | 视觉确认 |
| AC-5 | toddler 5min vs adult 5min → 字数差 ≥2 倍 | P0.1-P0.2 | 自动化测试 |
| AC-6 | toddler 0-3 min / adult 3-30 min 边界不报错 | P4.2 | 自动化测试 |
| AC-7 | 场景系数正确：bedtime 比 commute 慢 20% | P0.1 | 单元测试 |
| AC-8 | 超时长脚本自动回流 LLM 修正 ≤2 次 | P1.2 | 集成测试 |

---

## 9. 附录

### 9.1 数学公式汇总

```
有效速度 V_eff = (V_raw / E) × S
  V_raw = 纯朗读速度（字/min，查年龄表）
  E     = 膨胀系数（查年龄表）
  S     = 场景系数（查场景表）

目标字数 W = (T × 60 - R) × V_eff / 60
  T = 用户指定时长（min）
  R = 预留时间（开场+结尾，默认 10s）

预估时长 T_est = (W × E / V_raw) × 60 + R
  W = 实际脚本字数

偏差率 D = |T_est - T × 60| / (T × 60)

如果 D ≤ 0.10 → 通过
如果 D > 0.10 且偏差来源于字数:
  ΔW = W_target - W_actual
  修正动作:
    |ΔW|/W_target < 5%  → speed 微调（变速）
    5% ≤ |ΔW|/W_target → LLM 回流修正

分段数 N = ceil(W / SEGMENT_MAX[age])
  优先自然断点，次选均分
```

### 9.2 config.yaml 新增配置节

```yaml
# === 时长控制 (新增) ===
duration_control:
  enabled: true
  default_mode: auto                   # auto | fixed
  default_duration_min: 8              # 用户未指定时的默认值
  
  # 容许误差
  tolerance: 0.10                      # ±10%
  
  # 修正策略
  correction:
    speed_adjust_threshold: 0.05       # ≤5% 偏差 → 变速修正
    llm_reflow_threshold: 0.05         # >5% 偏差 → LLM 回流
    max_reflow_attempts: 2             # 最多修正 2 次
    fallback_to_speed: true            # 超最大回流 → 强制变速兜底
  
  # 预留时间（秒）
  reserved:
    opening: 5                         # 开场音乐
    closing: 3                         # 结尾留白
    per_segment_gap: 0.3               # 段落间额外间隙（秒）
  
  # 语速系数（年龄表）
  age_speed:
    toddler:
      raw_speed: 160                   # 字/min 纯朗读
      expansion: 1.60                  # 膨胀系数
      pause_between_sentences_ms: 800
      pause_between_paragraphs_ms: 1500
    preschool:
      raw_speed: 180
      expansion: 1.50
      pause_between_sentences_ms: 600
      pause_between_paragraphs_ms: 1200
    primary_lower:
      raw_speed: 200
      expansion: 1.40
      pause_between_sentences_ms: 500
      pause_between_paragraphs_ms: 1000
    primary_upper:
      raw_speed: 220
      expansion: 1.35
      pause_between_sentences_ms: 450
      pause_between_paragraphs_ms: 800
    middle_school:
      raw_speed: 240
      expansion: 1.30
      pause_between_sentences_ms: 400
      pause_between_paragraphs_ms: 700
    high_school:
      raw_speed: 250
      expansion: 1.25
      pause_between_sentences_ms: 350
      pause_between_paragraphs_ms: 600
    adult:
      raw_speed: 260
      expansion: 1.20
      pause_between_sentences_ms: 300
      pause_between_paragraphs_ms: 500
  
  # 场景系数
  scene_factors:
    commute: 1.00
    running: 1.15
    bedtime: 0.80
    parent_child: 0.85
    deep_learning: 0.90
    lunch_break: 1.10
  
  # 深度推断阈值（分钟）
  depth_thresholds:
    toddler:
      quick: 3
      max: 5
    preschool:
      quick: 3
      max: 8
    primary_lower:
      quick: 4
      standard: 8
      deep: 12
      max: 12
    primary_upper:
      quick: 4
      standard: 10
      deep: 15
      max: 15
    middle_school:
      quick: 4
      standard: 10
      deep: 18
      full: 25
    high_school:
      quick: 4
      standard: 10
      deep: 20
      full: 30
    adult:
      quick: 5
      standard: 10
      deep: 20
      full: 30
  
  # 分段配置
  segmentation:
    default_max_chars: 800             # 默认每段最大字数
    split_by_age:
      toddler:
        max_chars: 200
        preferred_break: "sentence"    # break type
        gap_ms: 800
      preschool:
        max_chars: 400
        preferred_break: "sentence"
        gap_ms: 600
      primary_lower:
        max_chars: 500
        preferred_break: "paragraph"
        gap_ms: 500
      primary_upper:
        max_chars: 600
        preferred_break: "paragraph"
        gap_ms: 450
      middle_school:
        max_chars: 700
        preferred_break: "section"
        gap_ms: 400
      high_school:
        max_chars: 800
        preferred_break: "section"
        gap_ms: 350
      adult:
        max_chars: 800
        preferred_break: "section"
        gap_ms: 300
    
    cross_fade_ms: 50
  
  # 进度反馈
  progress_feedback:
    enabled: true
    threshold_seconds: 120             # >2分钟开启反馈
    script_generation_template: "📖 正在精读《{book}》...\n   ─ 提取核心观点 ████░░░░ {progress}%"
    tts_progress_template: "🎧 正在生成音频 [{completed}/{total}]...\n   ████████████░░░░░░ {progress}%\n   {segment_status}"
    completion_template: "✅ 书籍解读已就绪！\n   ├─ 实际时长: {duration}\n   └─ 分段数: {segments}"

# === 原有 TTS 配置扩展 (新增分段相关) ===
tts:
  default_engine: "edge-tts"
  engine_limits:
    edge-tts:
      max_chars_per_request: 5000      # 建议控制在 800 以内
      recommended_chars: 800
    openai:
      max_chars_per_request: 4096
      recommended_chars: 600
    elevenlabs:
      max_chars_per_request: 5000
      recommended_chars: 800
    azure:
      max_chars_per_request: 10000
      recommended_chars: 1000
    volcengine:
      max_chars_per_request: 1000
      recommended_chars: 500
```

### 9.3 用户调用示例大全

```text
# === 场景 1: 一句话 + 时长 ===
「帮我解读《原子习惯》，10分钟」
  → duration=10, age=adult(default), scene=commute(default)
  → infer_depth: standard
  → target_words: ~1700 字
  → segments: 2 段 (800+900)

# === 场景 2: 时长 + 深度 ===
「帮我深度解读《思考快与慢》，15分钟」
  → duration=15, depth=deep, age=adult
  → 双约束: deep 结构(对比+批判) + 15min 字数限制
  → target_words: ~2600 字
  → segments: 3 段

# === 场景 3: 时长 + 年龄段 ===
「给我6岁女儿解读《夏洛的网》，5分钟」
  → duration=5, age=primary_lower
  → infer_depth: quick (primary_lower 5min=quick)
  → target_words: ~500 字
  → segments: 1 段

# === 场景 4: 时长 + 场景 ===
「睡前听《小王子》，10分钟，慢一点」
  → duration=10, scene=bedtime, speed=slow
  → infer_depth: standard
  → target_words: (normally 1700) × 0.8(bedtime) × 0.8(slow) = ~1000 字
  → segments: 1~2 段

# === 场景 5: 超长 ===
「我要《人类简史》全书精讲，30分钟」
  → duration=30, depth=full
  → target_words: ~5300 字
  → segments: 6 段
  → 系统提示: "这将生成约 30 分钟的精讲音频，预计耗时 2 分钟"

# === 场景 6: 极短 ===
「快速概览《刻意练习》，3分钟」
  → duration=3, age=adult
  → infer_depth: quick
  → target_words: ~500 字
  → segments: 1 段
```

### 9.4 关键代码接口设计

```python
# duration_controller.py — 时长控制器核心接口

@dataclass
class DurationConfig:
    """时长控制配置——消费方为 LLM prompt 生成器和分段管理器"""
    target_minutes: float
    age_group: str
    scene: str
    user_speed: str = "normal"          # slow / normal / fast
    specified_depth: str | None = None   # None = 自动推断
    tolerance: float = 0.10
    
    # 推导字段（由 DurationController 计算）
    inferred_depth: str = ""
    target_word_count: int = 0
    effective_speed_cpm: float = 0.0     # chars per minute (effective)
    estimated_segments: int = 1

class DurationController:
    """时长控制器主类"""
    
    def __init__(self, config: DurationConfig):
        self.config = config
        self._compute()
    
    def _compute(self):
        """计算所有推导字段"""
        # 1. 有效速度
        self.config.effective_speed_cpm = self._calc_effective_speed()
        
        # 2. 推断深度
        if self.config.specified_depth:
            self.config.inferred_depth = self.config.specified_depth
        else:
            self.config.inferred_depth = self._infer_depth()
        
        # 3. 目标字数
        self.config.target_word_count = self._calc_target_word_count()
        
        # 4. 预估分段数
        self.config.estimated_segments = self._estimate_segments()
    
    def get_script_prompt_extension(self) -> str:
        """返回附加到 LLM prompt 的字数约束指令"""
        w = self.config.target_word_count
        tol = int(w * self.config.tolerance)
        return (
            f"\n【字数约束】\n"
            f"本脚本目标时长: {self.config.target_minutes} 分钟\n"
            f"目标字数: 约 {w} 字 (容许范围 {w - tol}~{w + tol} 字)\n"
            f"深度等级: {self.config.inferred_depth}\n"
            f"注意: 输出脚本的总字数必须在 {w - tol} 到 {w + tol} 之间。\n"
            f"如果素材不足，优先精选最核心的内容；如果素材过多，优先保留最精彩的部分。\n"
        )
    
    def validate_script(self, script_word_count: int) -> tuple[bool, str]:
        """
        校验脚本字数是否在容许范围内
        返回 (是否通过, 修正指令)
        """
        target = self.config.target_word_count
        deviation = abs(script_word_count - target) / target
        
        if deviation <= self.config.tolerance:
            return (True, "ok")
        
        if script_word_count > target:
            return (False, f"trim_to:{target}")
        else:
            return (False, f"expand_to:{target}")
    
    def get_segment_config(self) -> dict:
        """返回分段配置"""
        age = self.config.age_group
        return SEGMENT_CONFIG_BY_AGE.get(age, SEGMENT_CONFIG_BY_AGE["adult"])
    
    def estimate_actual_duration(self, script_word_count: int) -> float:
        """根据实际字数预估实际时长（分钟）"""
        speed = self.config.effective_speed_cpm
        return script_word_count / speed + 10/60  # +10s 保留
    
    def _calc_effective_speed(self) -> float:
        age = self.config.age_group
        scene = self.config.scene
        from config import AGE_SPEED, SCENE_FACTORS
        
        raw = AGE_SPEED[age]["raw_speed"]
        exp = AGE_SPEED[age]["expansion"]
        scene_f = SCENE_FACTORS.get(scene, 1.0)
        
        # 用户速度调节
        speed_map = {"slow": 0.80, "normal": 1.00, "fast": 1.15}
        speed_f = speed_map.get(self.config.user_speed, 1.0)
        
        return (raw / exp) * scene_f * speed_f
    
    def _infer_depth(self) -> str:
        T = self.config.target_minutes
        age = self.config.age_group
        from config import DEPTH_THRESHOLDS
        
        thresholds = DEPTH_THRESHOLDS.get(age, DEPTH_THRESHOLDS["adult"])
        max_dur = thresholds.pop("max", 30)
        
        # 降序匹配
        for depth in ["full", "deep", "standard", "quick"]:
            if depth in thresholds and T >= thresholds[depth]:
                return depth
        return "quick"
    
    def _calc_target_word_count(self) -> int:
        speed = self.config.effective_speed_cpm
        available_min = self.config.target_minutes - 10/60  # 扣预留
        return int((speed * available_min) // 100 * 100)  # 向下取整到百
    
    def _estimate_segments(self) -> int:
        w = self.config.target_word_count
        max_chars = self.get_segment_config()["max_chars"]
        return max(1, (w + max_chars - 1) // max_chars)
```

---

> **文档结束**
>
> 本文档定义了 book-to-audio 技能中**时长控制系统**的完整设计方案。
> 配合 `product-design.md`（产品视角）、`architectural-design.md`（技术架构）、`age-group-design.md`（年龄段设计）使用。
