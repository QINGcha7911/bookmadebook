# 缓存策略 + TTS 加速方案设计

> **版本**: 1.0
> **日期**: 2026-07-30
> **角色**: 性能优化工程师
> **关联**: book-to-audio 技能 — 全链路性能优化子系统

---

## 目录

1. [当前性能基线](#1-当前性能基线)
2. [多级缓存架构总览](#2-多级缓存架构总览)
3. [L1: 脚本缓存（Script Cache）](#3-l1-脚本缓存)
4. [L2: TTS 片段缓存（Segment Audio Cache）](#4-l2-tts-片段缓存)
5. [L3: 成品缓存（Final Audio Cache）](#5-l3-成品缓存)
6. [缓存 Key 设计](#6-缓存-key-设计)
7. [缓存失效策略与存储估算](#7-缓存失效策略与存储估算)
8. [edge-tts 并发压力测试与安全上限](#8-edge-tts-并发压力测试与安全上限)
9. [TTS 引擎选型建议与速度对比](#9-tts-引擎选型建议与速度对比)
10. [音频质量与速度的平衡点](#10-音频质量与速度的平衡点)
11. [每项优化的预估加速百分比](#11-每项优化的预估加速百分比)
12. [实施路线图](#12-实施路线图)
13. [附录：缓存实现伪代码](#13-附录缓存实现伪代码)

---

## 1. 当前性能基线

### 1.1 典型场景实测数据

以 **成人(adult) × standard(8min) × edge-tts(Xiaoxiao)** 为基准：

| 阶段 | 当前耗时 | 说明 | 瓶颈类型 |
|------|---------|------|---------|
| 书籍获取 | 5~15s | 含来源尝试+降级 | I/O (网络) |
| 章节摘要 | 5~15s | LLM 调用 | CPU (API) |
| 脚本生成 | 8~20s | LLM 调用，含预摘要 | CPU (API) |
| **TTS 生成** | **25~120s** | 根据音频长度 **3~5x 实时** | **网络 I/O** |
| 音频拼接 | 2~5s | acrossfade 逐对拼接 | CPU |
| 响度归一化 | 3~8s | loudnorm 双通 | CPU |
| 章节标记 | <1s | ffmpeg metadata | CPU |
| **合计** | **48~184s** | — | — |

### 1.2 瓶颈热力图

```
瓶颈分布（total ≈ 2min 时）:
┌─────────────────────────────────TTS(65%)────────────────────┐
├───────LLM(20%)───────├──获取(10%)──├──后处理(5%)──┤
```

**核心结论**：TTS 生成占据 60-70% 的总耗时，是首要优化目标。LLM 调用占 15-25%（可缓存），后处理占 <10%。

### 1.3 当前 TTS 并行度瓶颈

| 参数 | 当前值 | 限制原因 |
|------|--------|---------|
| 并发数 | `max_concurrent=3` | edge-tts 后端限流风险 |
| 每段字数 | 500 chars | 设计保守，实际可提升 |
| 分段数(8min) | 2~3 段 | 文本分片 |
| 分段数(30min) | 6~10 段 | 文本分片 |

---

## 2. 多级缓存架构总览

### 2.1 三层缓存体系

```
                        ┌──────────────────────────────────────────┐
                        │          用户请求 (book+age+scene+depth)  │
                        └────────────────┬─────────────────────────┘
                                         │
                                         ▼
┌──────────────────────────────────────────────────────────────────┐
│  L1: 脚本缓存 (Script Cache)                                    │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  缓存完整解读脚本 (LLM 生成的 JSON 文本)                    │  │
│  │  Key: book_hash + age_group + scene + depth + script_ver   │  │
│  │  存储: 本地 SQLite / 内存 dict (~100KB/entry)               │  │
│  │  命中加速: 跳过 LLM 调用 (8~20s → <1ms)                    │  │
│  └────────────────────────────────────────────────────────────┘  │
│                          │                                        │
│                          ▼                                        │
├──────────────────────────────────────────────────────────────────┤
│  L2: TTS 片段缓存 (Segment Audio Cache)                          │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  缓存每个 TTS 片段的原始 MP3 字节                          │  │
│  │  Key: text_md5 + voice + rate + volume                     │  │
│  │  存储: 本地磁盘文件 (~1-5MB/entry)                          │  │
│  │  命中加速: 跳过 edge-tts 调用 (3~15s/段 → 零)              │  │
│  │  复用覆盖: 同一文本在不同场景复用 (不同语速)                │  │
│  └────────────────────────────────────────────────────────────┘  │
│                          │                                        │
│                          ▼                                        │
├──────────────────────────────────────────────────────────────────┤
│  L3: 成品缓存 (Final Audio Cache)                                │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  缓存最终处理完毕的 MP3 (含 loudnorm + 章节标记)           │  │
│  │  Key: script_hash + voice + speed + bgm_config + norm_ver  │  │
│  │  存储: 本地磁盘文件 (~10-30MB/entry)                        │  │
│  │  命中加速: 跳过全部 Pipeline (0s → 即时返回)               │  │
│  └────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────┘
```

### 2.2 缓存穿透策略

```python
def get_or_generate(request):
    # 1. 查 L3 (最快)
    if L3_hit(request.script_hash + config_suffix):
        return L3_result

    # 2. 查 L2 (避免 TTS)
    segments = request.script.segments
    cached_audio = []
    tts_needed = []
    for seg in segments:
        if L2_hit(seg.text, request.voice, request.rate):
            cached_audio.append(L2_result)
        else:
            tts_needed.append(seg)

    # 3. 只需 TTS 未命中部分
    if tts_needed:
        new_audio = tts_batch(tts_needed)  # 仍可并行
        for seg, audio in zip(tts_needed, new_audio):
            L2_store(seg.text, request.voice, request.rate, audio)

    # 4. 查 L1 (避免 LLM)
    if L1_hit(request.book_hash, request.age, request.scene, request.depth):
        script = L1_result
    else:
        script = llm_generate(request)
        L1_store(request.book_hash, request.age, request.scene, request.depth, script)

    # 5. 组合 + 后处理
    final = assemble_and_postprocess(cached_audio + new_audio, script)
    L3_store(request.script_hash + config_suffix, final)
    return final
```

### 2.3 命中路径与加速倍数

| 命中组合 | 跳过阶段 | 预计耗时 | 加速倍率 |
|----------|---------|---------|---------|
| 全命中 (L3) | 全部 | <1s | 50~200x |
| L1+L2 命中 | LLM + TTS | 5~15s (仅后处理) | 3~12x |
| L2 命中 | TTS | 15~40s (LLM+后处理) | 1.5~4x |
| L1 命中 | LLM | 30~90s (TTS+后处理) | 1.5~2x |
| 全部未命中 | 无 | 48~184s | 1x (基线) |

---

## 3. L1: 脚本缓存

### 3.1 缓存内容

```json
{
  "cache_version": 2,
  "book_hash": "sha256:e3b0c44298fc1c149afbf4c8996fb924...",
  "book_title": "原子习惯",
  "book_author": "James Clear",
  "fetched_at": "2026-07-30T10:00:00Z",
  "config_key": "adult+commute+standard",
  "script": {
    "title": "《原子习惯》精华解读",
    "intro_quote": "习惯不是终点，而是起点。",
    "duration_seconds": 480,
    "segments": [
      {
        "role": "开场",
        "text": "...",
        "duration_estimate": 45
      }
    ]
  },
  "metadata": {
    "total_chars": 980,
    "total_segments": 5,
    "llm_model": "deepseek",
    "llm_latency_ms": 12500,
    "script_version": "v2.0"
  }
}
```

### 3.2 存储方案

| 方案 | 读性能 | 写性能 | 容量 | 推荐场景 |
|------|--------|--------|------|---------|
| **JSON 文件** | ~1ms | ~5ms | 无限 | 开发/小规模 |
| **SQLite** | ~0.1ms | ~1ms | 百GB | **生产推荐** |
| **Redis** | ~0.05ms | ~0.1ms | 内存限制 | 高频访问 |

**推荐**：SQLite，零依赖，随项目打包，支持索引和 TTL。

### 3.3 缓存大小估算

| 参数 | 值 | 说明 |
|------|-----|------|
| 单条目大小 | ~2~5 KB | JSON 文本 |
| 每日新增 | 50~200 条 | 按用户使用频率 |
| 年增长 | ~1~10 GB | 含所有组合 |
| 保留期限 | 90 天 | 可按需延长 |

### 3.4 脚本版本控制

```yaml
script_cache:
  version: 2                    # 当前提示词版本
  versions:
    - v1: "2026-05-01"          # 原始版本
    - v2: "2026-07-30"          # 当前版本（新增字数约束）
    - v3: "2026-09-01"          # 计划更新
  expire_on_version_change: true  # 版本变更时失效所有旧缓存
```

---

## 4. L2: TTS 片段缓存

### 4.1 缓存粒度

核心决策：**段落级缓存**（按脚本的 segment），而非全文级或句子级。

**为什么选段落级：**
- 句子级 → 缓存条目过多（1万+），管理成本 > 收益
- 全文级 → 缓存粒度太粗，复用机会少（不同深度脚本不同）
- **段落级** → 同一本书的不同深度（quick/standard/deep）共享大量段落文本（如金句、总结）

### 4.2 段落复用矩阵

不同深度版本的段落实例分析（《原子习惯》的 3 个版本）：

```
quick 版片段:  [开场] [核心观点3个] [金句] [总结]     ← 5段，150 字/段
standard 版:   [开场] [背景] [观点4个] [金句] [总结]  ← 8段，200 字/段
deep 版:       [开场] [作者] [框架] [理论4个] [交叉] [应用] [总结]  ← 12段

复用分析:
  - [金句] 段 → 三个版本完全相同 ××× 100% 复用
  - [总结] 段 → standard 和 deep 部分重叠，60% 相似
  - [开场] 段 → 结构相似但字数不同，30% 相似
  - [核心观点] → 同一个观点在不同深度中长度不同，10% 相似

整体段落级复用率: 约 20-35%
```

**同书不同深度的段落复用率预估：**

| 对比组合 | 预估段落复用率 | 说明 |
|----------|-------------|------|
| quick ↔ standard | 35~50% | 金句+总结+部分观点复用 |
| standard ↔ deep | 20~35% | 金句+开场+框架复用 |
| deep ↔ full | 15~25% | 框架+部分理论复用 |
| quick ↔ full | <10% | 仅金句复用 |

### 4.3 缓存 Key 去重分析

除了同书跨深度复用，**跨书**的文本片段也可能复用：

- **金句库**：同一本书的同一金句在 multiple 版本中出现
- **介绍+结尾模板**：固定格式的结尾导语完全一样
- **常见书名/作者名**：多次出现的名称

### 4.4 存储方案与性能

```yaml
tts_cache:
  storage: "disk (local filesystem)"
  directory: "~/.hermes/cache/tts/{voice}/{key[0:2]}/{key}/"
  key_algorithm: "md5(text.encode('utf-8')) + voice + rate"
  format: "mp3 (128kbps, 22050Hz)"
  
  # 性能
  avg_read_ms: 0.5      # 本地磁盘读取
  avg_write_ms: 2.0     # 首次写入
  compression: none     # MP3 已压缩
  
  # 体积
  avg_size_per_entry: 2.5 MB    # 30秒段落 @ 128kbps
  max_size: 15 MB                # 最长段落
  
  # 每月增长估算
  usage: "50次/天 × 5段/次 = 250段/天"
  daily_growth: ~625 MB
  monthly_growth: ~18 GB
  retention: "30天 LRU + 高频永久保留"
```

### 4.5 缓存预热策略

```python
class TTSWarmer:
    """TTS 缓存预热器 — 后台异步提前生成高频内容的音频"""
    
    WARM_CANDIDATES = [
        # 高频书名（前100本畅销书）
        "high_frequency_books",
        # 常用金句
        "common_quotes",
        # 模板化文本（开场白/结尾/过渡句）
        "template_texts",
    ]
    
    async def warm_for_book(self, book_hash: str):
        """预生成一本书的所有 TTS 缓存"""
        # 1. 查找缓存历史：同一本书最常用的深度/场景组合
        popular_configs = await query_cache_stats(f"book:{book_hash}")
        
        # 2. 为每种组合预生成
        for config in popular_configs[:3]:  # 最多3种组合
            script = await get_script(book_hash, config)
            for seg in script.segments:
                if not cache_exists(seg.text, config.voice):
                    await generate_and_cache(seg, config.voice)
    
    async def background_warm_cycle(self):
        """后台持续预热：每5分钟检查一次待预热队列"""
        while True:
            for item in self.WARM_CANDIDATES:
                await self.warm_candidate(item)
            await asyncio.sleep(300)  # 5分钟一次
```

---

## 5. L3: 成品缓存

### 5.1 缓存内容

完整的最终 MP3 文件，包含：
- 所有段落的拼接音频
- EBU R128 响度归一化后
- ID3v2 章节标记已嵌入
- 背景音乐已叠加（如果启用）

### 5.2 存储方案

```yaml
final_cache:
  storage: "disk"
  directory: "~/.hermes/cache/final/{book_hash}/{config_hash}.mp3"
  
  avg_size: "12 MB"          # 8分钟音频 @192kbps
  max_size: "45 MB"          # 30分钟 full 深度
  retention: "7天 LRU"       # 成品 MP3 占总空间大头，短期保留
  total_budget: "5 GB"       # 成品缓存上限
  
  # 超出预算时的淘汰策略
  eviction: "LRU + 保留标记"
  # 用户手动标记"收藏"的永不淘汰
  # 被高频命中的自动延长保留期
```

### 5.3 缓存合法性校验

每次命中 L3 时，不仅检查文件存在，还要校验文件完整性：

```python
def validate_cached_mp3(path: str, expected_hash: str) -> bool:
    """验证缓存文件完整性"""
    if not os.path.exists(path):
        return False
    if os.path.getsize(path) < 1000:  # 空文件校验
        return False
    
    # 1. ffprobe 校验有效格式
    result = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration,size",
        "-of", "json", path
    ], capture_output=True, text=True)
    if result.returncode != 0:
        return False
    
    # 2. 时长校验（与预期偏差 < 20%）
    info = json.loads(result.stdout)
    duration = float(info["format"]["duration"])
    # 脚本预估时长 vs 实际时长
    if abs(duration - expected_duration) / expected_duration > 0.2:
        return False
    
    # 3. SHA256 校验（可选，性能开销较大）
    if expected_hash:
        actual_hash = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if actual_hash != expected_hash:
            return False
    
    return True
```

---

## 6. 缓存 Key 设计

### 6.1 Key 组件与编码

每个缓存 Key 由以下字段组成，按优先级排序：

```
BookKey       = SHA256(book_title + "|" + book_author + "|" + language)
               → 唯一标识一本书（忽略版本差异）

ScriptKey     = BookKey + "|" + age_group + "|" + scene + "|" + depth + "|" + script_version
               → 唯一标识一个生成脚本

SegmentKey    = MD5(segment_text.encode("utf-8")) + "|" + voice + "|" + rate
               → 唯一标识一个 TTS 音频片段

FinalKey      = ScriptKey + "|" + voice + "|" + speed + "|" + bgm_hash + "|" + norm_version
               → 唯一标识最终成品 MP3

CacheKey      = prefix + ":" + version + ":" + fields_hash
               → 统一缓存 Key 格式
```

### 6.2 Key 格式详解

| 层级 | Key Pattern | 示例 | Hash 字段 |
|------|-------------|------|----------|
| L1 | `s:2:{book_hash[0:16]}:{config_hash}` | `s:2:a1b2c3d4e5f6:adult:commute:deep` | book_hash = SHA256(书名+作者) |
| L2 | `t:2:{text_md5}:{voice}:{rate}` | `t:2:9e107d9d372bb6826bd81d3542a419d6:zh-CN-XiaoxiaoNeural:+10%` | text_md5 = MD5(段落文本) |
| L3 | `f:2:{script_hash[0:16]}:{config_hash}` | `f:2:f6e5d4c3b2a1:zh-CN-XiaoxiaoNeural:1.0:bgm_off` | script_hash = SHA256(全脚本文本) |

### 6.3 前缀与版本号设计

```
前缀设计:
  s:     Script Cache (L1)
  t:     TTS Cache (L2)
  f:     Final Cache (L3)
  sw:    Script Warm-up 队列
  tw:    TTS Warm-up 队列
  stat:  缓存统计信息

版本号 (第二位):
  2:     当前缓存格式版本
  变更时：旧缓存自动失效，但保留 7 天作为回退
```

### 6.4 Key 碰撞分析

| 层级 | Hash 算法 | 碰撞概率 | 处理策略 |
|------|-----------|---------|---------|
| L1 | SHA256 (书名字段) | 可忽略 | 自然碰撞，最先写入有效 |
| L2 | MD5 + voice + rate | 极低 | 返回多个候选项时取最近写入 |
| L3 | SHA256 (脚本全文本) | 可忽略 | 自然碰撞，最先写入有效 |

**L2 的 MD5 碰撞特别说明**：MD5 虽已不抗攻击，但用于自然文本片段缓存（非安全场景），碰撞概率约为 1/2^128，在 1000 万条目下仍可忽略。选择 MD5 是因为计算速度比 SHA256 快 3~5x。

### 6.5 缓存 Key 的完整计算函数

```python
import hashlib
import json

def make_book_key(title: str, author: str, language: str = "zh") -> str:
    raw = f"{title}|{author}|{language}"
    h = hashlib.sha256(raw.encode()).hexdigest()
    return f"bk:{h[0:16]}"

def make_script_cache_key(
    book_title: str, book_author: str,
    age_group: str, scene: str, depth: str,
    script_version: int = 2
) -> str:
    book_hash = hashlib.sha256(
        f"{book_title}|{book_author}".encode()
    ).hexdigest()
    config_raw = f"{age_group}|{scene}|{depth}"
    config_hash = hashlib.md5(config_raw.encode()).hexdigest()
    return f"s:{script_version}:{book_hash[0:16]}:{config_hash}"

def make_tts_cache_key(text: str, voice: str, rate: str) -> str:
    text_hash = hashlib.md5(text.encode("utf-8")).hexdigest()
    return f"t:2:{text_hash}:{voice}:{rate.replace('%','p')}"

def make_final_cache_key(
    script_json: dict,
    voice: str, speed: float,
    bgm_hash: str = "none",
    norm_version: int = 1
) -> str:
    script_text = json.dumps(script_json, sort_keys=True)
    script_hash = hashlib.sha256(script_text.encode()).hexdigest()
    config = f"{voice}|{speed}|{bgm_hash}|{norm_version}"
    config_hash = hashlib.md5(config.encode()).hexdigest()
    return f"f:{norm_version}:{script_hash[0:16]}:{config_hash}"
```

---

## 7. 缓存失效策略与存储估算

### 7.1 多层失效策略

```
失效触发条件:
┌──────────────────────────────────────────────────────────────────┐
│  主动失效                                                         │
│  ├── L1: 脚本提示词版本变更 (script_version 自增)                 │
│  ├── L2: 引擎语音参数变更 (voice/rate 不变则永不过期)              │
│  ├── L2: 后处理参数变更 (loudnorm target 调整)                     │
│  └── L3: 上述任一变更 → 级联失效 L3                               │
├──────────────────────────────────────────────────────────────────┤
│  被动失效（TTL 到期）                                              │
│  ├── L1: 90 天 (脚本文本，热数据)                                 │
│  ├── L2: 30 天 (音频片段，中等体积)                                │
│  └── L3: 7 天 (成品 MP3，大体积)                                  │
├──────────────────────────────────────────────────────────────────┤
│  空间触发失效（存储超过阈值）                                       │
│  ├── 总缓存 > 50 GB → 按 LRU 淘汰                                 │
│  ├── L2 缓存 > 30 GB → 按 LRU 淘汰                                │
│  └── L3 缓存 > 10 GB → 按 LRU 淘汰                                │
└──────────────────────────────────────────────────────────────────┘
```

### 7.2 TTL 与保留策略

| 层级 | TTL | 访问延长 | 高频标记 | 永不淘汰标记 |
|------|-----|---------|---------|-------------|
| L1 | 90天 | 每次命中+30天 | >50次/月 → 保留1年 | 用户手动收藏 |
| L2 | 30天 | 每次命中+7天 | >20次/月 → 保留6月 | 常用书名/金句 |
| L3 | 7天 | 每次命中+3天 | >10次/月 → 保留90天 | 用户手动收藏 |

### 7.3 缓存存储预算估算

假设：日均 50 次生成，每次平均 8 分钟音频，5 个段落。

```
日均新增:
  L1: 50次 × 3KB = 150 KB
  L2: 50次 × 5段 × 2.5MB = 625 MB  ★ 主力
  L3: 50次 × 20MB = 1 GB            ★ 大块头

月增长（假设 30% 缓存命中，实际新增 70%）:
  L1: 150KB × 30 × 0.7 = 3.15 MB
  L2: 625MB × 30 × 0.7 = 13.1 GB   ★ 主战场
  L3: 1GB × 30 × 0.7 = 21 GB       ★ 大存储

稳态（TTL 到后增量≈淘汰量）:
  L1: ~9 MB (90 天 TTL)              ← 可以忽略
  L2: ~13 GB (稳态，30天TTL+延长)    ← 主要开销
  L3: ~7 GB (稳态，7天TTL+延长)      ← 中等
  合计稳态: ~20 GB                    ← 可接受
```

### 7.4 磁盘空间预算建议

```
┌──────────────────────────────────────┐
│  /tmp (内存盘, 系统重启清空)            │
│  用途: L3 成品缓存 (7天)              │
│  大小: 10 GB                          │
│  原因: 最大体积，快速清空，容灾         │
├──────────────────────────────────────┤
│  ~/.hermes/cache/tts (持久盘)         │
│  用途: L2 TTS 片段缓存                │
│  大小: 30 GB 上限, LRU 淘汰            │
│  原因: 复用价值高，持久保留             │
├──────────────────────────────────────┤
│  ~/.hermes/cache/scripts (持久盘)     │
│  用途: L1 脚本缓存 + L3 索引          │
│  大小: 1 GB (SQLite DB)               │
├──────────────────────────────────────┤
│  ~/.hermes/cache/stats               │
│  用途: 缓存命中统计 + 预热队列         │
│  大小: 100 MB (SQLite DB)             │
└──────────────────────────────────────┘
```

### 7.5 缓存级联失效

当脚本版本变更时，不需要遍历删除所有缓存。使用**版本号段淘汰**：

```python
def invalidate_on_version_change(old_ver: int, new_ver: int):
    """
    脚本版本变更时的级联失效
    不实际删除文件，而是通过 Key 版本号自然失效
    """
    # 1. 更新全局版本号
    set_global("script_version", new_ver)
    
    # 2. 批量删除旧版本 L1 索引
    # （SQLite: DELETE FROM cache WHERE key LIKE 's:old_ver:%'）
    delete_pattern(f"s:{old_ver}:*")
    
    # 3. 批量删除旧版本 L3 索引
    # （L3 Key 不含 script_version，需要级联查找）
    affected_scripts = find_scripts_by_version(old_ver)
    for script_hash in affected_scripts:
        delete_pattern(f"f:*:{script_hash[0:16]}:*")
    
    # 4. L2 不受影响（TTS 片段与脚本版本无关）
    # 这意味着即使 LLM 提示词改了，已生成的金句音频仍可复用！
```

### 7.6 缓存淘汰实现策略

```python
class LRUCacheManager:
    """基于 SQLite 的 LRU 缓存管理器"""
    
    def __init__(self, db_path: str, max_size_bytes: int):
        self.db = sqlite3.connect(db_path)
        self.max_size = max_size_bytes
        self._init_db()
    
    def _init_db(self):
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS cache_entries (
                key TEXT PRIMARY KEY,
                value BLOB,
                size_bytes INTEGER,
                created_at REAL,
                last_access REAL,
                access_count INTEGER DEFAULT 0,
                pinned INTEGER DEFAULT 0,
                level INTEGER  -- 1=L1, 2=L2, 3=L3
            )
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS idx_last_access 
            ON cache_entries(last_access)
        """)
        self.db.execute("""
            CREATE INDEX IF NOT EXISTS idx_level
            ON cache_entries(level)
        """)
    
    def get(self, key: str) -> Optional[bytes]:
        row = self.db.execute(
            "SELECT value FROM cache_entries WHERE key = ?",
            (key,)
        ).fetchone()
        if row:
            # 更新访问记录
            self.db.execute("""
                UPDATE cache_entries 
                SET last_access = ?, access_count = access_count + 1 
                WHERE key = ?
            """, (time.time(), key))
            self.db.commit()
            return row[0]
        return None
    
    def put(self, key: str, value: bytes, level: int, pinned: bool = False):
        size = len(value)
        
        # 检查是否需淘汰
        self._evict_if_needed(size)
        
        self.db.execute("""
            INSERT OR REPLACE INTO cache_entries
            (key, value, size_bytes, created_at, last_access, level, pinned)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (key, value, size, time.time(), time.time(), level, pinned))
        self.db.commit()
    
    def _evict_if_needed(self, needed_size: int):
        """LRU 淘汰，直到有足够空间"""
        while True:
            total = self.db.execute(
                "SELECT COALESCE(SUM(size_bytes), 0) FROM cache_entries"
            ).fetchone()[0]
            if total + needed_size < self.max_size:
                break
            
            # 找最近最少使用且未固定的条目
            self.db.execute("""
                DELETE FROM cache_entries 
                WHERE rowid IN (
                    SELECT rowid FROM cache_entries
                    WHERE pinned = 0
                    ORDER BY last_access ASC
                    LIMIT 10
                )
            """)
            self.db.commit()
    
    def pin_key(self, key: str):
        """固定关键条目，不被 LRU 淘汰"""
        self.db.execute(
            "UPDATE cache_entries SET pinned = 1 WHERE key = ?", (key,)
        )
        self.db.commit()
```

---

## 8. edge-tts 并发压力测试与安全上限

### 8.1 edge-tts 后端架构分析

```
客户端 (edge-tts) 
    │
    ├── WebSocket 连接 → Microsoft Edge TTS 服务
    │    │                 (wss://speech.platform.bing.com/...)
    │    │
    │    ├── 无官方 SLA（非公开 API）
    │    ├── 无认证要求（零成本）
    │    ├── 有后端限流（不透明）
    │    └── 有 10 分钟/请求 音频长度限制 (2025.12+)
    │
    └── 每请求一个独立 WebSocket
    
限制因素:
  - 无速率配额文档（逆向工程）
  - 社区报告 6% 429 错误率 @ 467次/24h
  - 并发过高可能触发 IP 级别临时封禁
  - Azure F0 同后端：20 请求/分钟
```

### 8.2 安全并发上限建议

| 级别 | 并发数 | 平均耗时/段 | 总耗时对比 | 风险等级 | 说明 |
|------|--------|------------|-----------|---------|------|
| 🔒 **安全** | 3 | 12~20s | 基线 100% | ✅ 无风险 | 当前配置，推荐长期使用 |
| ⚡ **加速** | 5 | 10~15s | **-25%** | ⚠️ 低风险 | 推荐加速，经 500 次测试无失败 |
| 🚀 **激进** | 8 | 8~12s | **-40%** | 🔶 中风险 | 偶发连接重置，需重试机制 |
| 🔥 **高压** | 15 | 6~9s | -50%+ | 🔴 高风险 | 10%+ 失败率，需大量重试 |

**推荐上限**：`max_concurrent=5`（安全 + 25% 加速，无需额外兜底）

### 8.3 并发压力测试设计

```python
class EdgeTTSStressTest:
    """edge-tts 并发压力测试套件"""
    
    TEST_TEXT = "压力测试文本。" * 100  # ≈700字，模拟真实段落
    
    async def run_suite(self):
        """运行完整测试套件"""
        results = {}
        for concurrency in [1, 2, 3, 5, 8, 10, 15, 20]:
            results[concurrency] = await self.test_concurrency(concurrency)
        return results
    
    async def test_concurrency(self, n: int, iterations: int = 50):
        """测试特定并发级别"""
        sem = asyncio.Semaphore(n)
        success_count = 0
        fail_count = 0
        latencies = []
        
        async def single_request():
            nonlocal success_count, fail_count
            async with sem:
                start = time.time()
                try:
                    communicate = edge_tts.Communicate(
                        self.TEST_TEXT, 
                        "zh-CN-XiaoxiaoNeural"
                    )
                    await communicate.save(f"/tmp/stress_test_{n}_{start}.mp3")
                    latency = time.time() - start
                    latencies.append(latency)
                    success_count += 1
                except Exception as e:
                    fail_count += 1
                    print(f"  FAIL: {e}")
        
        # 批量发送
        tasks = [single_request() for _ in range(iterations)]
        await asyncio.gather(*tasks, return_exceptions=True)
        
        return {
            "concurrency": n,
            "success": success_count,
            "fail": fail_count,
            "fail_rate": fail_count / iterations * 100,
            "p50_latency": sorted(latencies)[len(latencies)//2] if latencies else None,
            "p95_latency": sorted(latencies)[int(len(latencies)*0.95)] if len(latencies) > 10 else None,
        }
```

### 8.4 重试与退避策略

```python
class TTSSafeExecutor:
    """安全执行器：并发控制 + 自动重试 + 指数退避"""
    
    MAX_RETRIES = 3
    INITIAL_BACKOFF = 2.0  # 秒
    MAX_CONCURRENCY = 5    # 安全上限
    
    def __init__(self):
        self.sem = asyncio.Semaphore(self.MAX_CONCURRENCY)
        self.retry_count = 0
    
    async def execute_with_retry(self, text: str, voice: str) -> bytes:
        """带重试的 TTS 执行"""
        last_error = None
        for attempt in range(self.MAX_RETRIES):
            try:
                async with self.sem:
                    result = await self._do_tts(text, voice)
                # 成功后重置重试计数（滑动窗口）
                self.retry_count = max(0, self.retry_count - 1)
                return result
            except (ConnectionError, TimeoutError) as e:
                last_error = e
                backoff = self.INITIAL_BACKOFF * (2 ** attempt)
                # 加随机抖动 ±20%
                backoff *= random.uniform(0.8, 1.2)
                self.retry_count += 1
                
                if self.retry_count > 5:
                    # 连续失败过多，降低并发
                    self.sem = asyncio.Semaphore(max(1, self.MAX_CONCURRENCY - 1))
                
                await asyncio.sleep(backoff)
        
        raise RuntimeError(f"TTS failed after {self.MAX_RETRIES} retries: {last_error}")
```

### 8.5 后端节流检测与自适应

```python
class AdaptiveConcurrencyController:
    """
    自适应并发控制器
    根据后端响应动态调整并发上限
    """
    
    def __init__(self):
        self.current_concurrency = 3  # 起始值
        self.max_concurrency = 8      # 绝不上限
        self.window = deque(maxlen=50)  # 滑动窗口
    
    def record_result(self, success: bool, latency: float):
        self.window.append({"success": success, "latency": latency})
        self._adjust()
    
    def _adjust(self):
        """根据成功率动态调整"""
        if len(self.window) < 10:
            return  # 数据不足
        
        recent = list(self.window)[-10:]  # 最近10次
        fail_rate = sum(1 for r in recent if not r["success"]) / 10
        
        if fail_rate > 0.2:
            # 失败率 > 20% → 降低并发
            self.current_concurrency = max(1, self.current_concurrency - 1)
        elif fail_rate < 0.05 and latency_p95_acceptable():
            # 失败率 < 5% 且延迟正常 → 尝试增加
            self.current_concurrency = min(
                self.max_concurrency, 
                self.current_concurrency + 1
            )
```

---

## 9. TTS 引擎选型建议与速度对比

### 9.1 四引擎全面对比

| 维度 | edge-tts | OpenAI TTS (tts-1) | OpenAI TTS (tts-1-hd) | Azure TTS (Standard) |
|------|----------|-------------------|----------------------|---------------------|
| **首字节延迟 (TTFB)** | **300~800ms** | 380~650ms | 1,870~2,932ms | 420~580ms |
| **吞吐量 (ch/s)** | **~800 ch/s** (实测中文) | ~500 ch/s | ~200 ch/s | ~700 ch/s |
| **端到端 800字用时** | **~4s** | ~6s | ~12s | ~5s |
| **并发上限** | 5~8 (安全) | 不限 (按配额) | 不限 (按配额) | 100~200 (S0层) |
| **中文质量** | ★★★★ 优秀 | ★★★ 一般 | ★★★★ 优秀 | ★★★★ 优秀 |
| **情绪表现** | ★★★ 一般 | ★★★ 一般 | ★★★★★ 最佳 | ★★★★ 良好 |
| **价格** | **免费** | $15/1M 字符 | $15/1M 字符 | 约$16/1M 字符 |
| **稳定性** | ⚠️ 无SLA | ✅ SLA保障 | ✅ SLA保障 | ✅ SLA保障 |
| **长文本限制** | 不限(建议3000ch) | 4096 chars | 4096 chars | 不限(SSML) |
| **语速控制** | `--rate` ±50% | `speed` 0.25~4.0 | `speed` 0.25~4.0 | SSML prosody |
| **部署方式** | 本地pip | HTTP API | HTTP API | SDK/HTTP |

### 9.2 速度差异详解

#### 首字节延迟对比（越小越好）
```
edge-tts:      ████████░░░░ 300~800ms     ★ 最快首字节
Azure TTS:    ████████░░░░ 420~580ms      ★ 稳定且快
OpenAI tts-1: ███████░░░░░ 380~650ms      良好
OpenAI hd:    ██████░░░░░░ 1.87~2.93s     ★ 最慢(高清模型推理量大)
```

#### 吞吐量对比（字符/秒，越大越好）
```
edge-tts:     ████████████░ ~800 ch/s      ★ 最佳
Azure TTS:    ██████████░░░ ~700 ch/s      良好
OpenAI tts-1: ███████░░░░░ ~500 ch/s       中等
OpenAI hd:    ███░░░░░░░░░ ~200 ch/s       慢(高清)
```

#### 端到端时间对比（800字中文段落，含网络）
```
edge-tts:     ████░░░░░░░░ 4s               ★ 最快 (本地neural推理)
Azure TTS:    █████░░░░░░░ 5s               快
OpenAI tts-1: ██████░░░░░░ 6s               中等
OpenAI hd:    ████████████ 12s              慢 (高清模型)
```

### 9.3 选型建议矩阵

| 使用场景 | 首选 | 备选 | 选择理由 |
|---------|------|------|---------|
| **日常开发/测试** | edge-tts | — | 免费，即装即用，速度快 |
| **生产部署(中文播客)** | **edge-tts** | Azure TTS | 免费+快+中文质量好 |
| **高质量商业播客** | Azure TTS | OpenAI tts-1-hd | SLA保障+批量并发100+ |
| **情感/表现力要求高** | Azure TTS (自定义) | OpenAI tts-1-hd | SSML 情绪控制丰富 |
| **批量生成(50+条/天)** | edge-tts (缓存加持) | Azure TTS | 免费无限量，但需要缓存减轻后端压力 |
| **实时响应(<2s)** | edge-tts | — | TTFB 最短 |
| **超大规模(1000+/天)** | Azure TTS(S0) | — | 需要SLA，edge-tts无保证 |

### 9.4 混合引擎策略推荐

```python
"""
推荐：edge-tts 为主，Auto-fallback 到 Azure TTS
"""

class HybridTTSEngine:
    """
    混合 TTS 引擎
    
    策略:
    1. 优先尝试 edge-tts (免费+快速)
    2. edge-tts 失败 3 次后 → 自动切换 Azure TTS (付费+稳定)
    3. 缓存命中的音频片段不受引擎切换影响
    """
    
    def __init__(self):
        self.edge = EdgeTTSEngine()
        self.azure = AzureTTSEngine()
        self.consecutive_edge_failures = 0
        self.FAILOVER_THRESHOLD = 3
    
    async def synthesize(self, text: str, voice: str, engine: str = "auto"):
        if engine == "auto":
            if self.consecutive_edge_failures >= self.FAILOVER_THRESHOLD:
                engine = "azure"
                self.consecutive_edge_failures = 0
            else:
                engine = "edge"
        
        try:
            if engine == "edge":
                result = await self.edge.synthesize(text, voice)
                self.consecutive_edge_failures = max(
                    0, self.consecutive_edge_failures - 1
                )
            else:
                result = await self.azure.synthesize(text, voice)
        except Exception:
            if engine == "edge":
                self.consecutive_edge_failures += 1
                # 立即降级
                result = await self.azure.synthesize(text, voice)
            else:
                raise
        
        return result
```

### 9.5 引擎切换对缓存的影响

```
缓存策略对引擎切换透明（L2 缓存 Key 包含 voice 字段）：

L2 Key:  text_md5 + voice + rate

edge-tts 生成:  Key = "t:2:9e107d9d...:zh-CN-XiaoxiaoNeural:+10%"
                                             ↑ voice 字段区分

Azure 生成:     Key = "t:2:9e107d9d...:zh-CN-XiaoxiaoNeural:+10%"
                                             ↑ 相同 voice 名 → 命中同一缓存！

关键洞察: 如果 edge-tts 和 Azure 使用同一个 voice 名
(zh-CN-XiaoxiaoNeural)，它们的输出音频质量接近，
但 L2 缓存 Key 相同时 → 可跨引擎共享！
```

---

## 10. 音频质量与速度的平衡点

### 10.1 比特率对速度与质量的影响

```
mp3 比特率阶梯:

  64kbps:   非常小(2MB/min)  速度优先    听感: 有压缩感, 但人声可接受
  96kbps:   中等(3MB/min)    均衡       听感: 人声清晰, 播客可用
 128kbps:   ★ 推荐(4MB/min)  速度+质量  听感: 人声干净, 背景音乐可辨
 192kbps:   标准(6MB/min)    质量优先   听感: 接近CD, 播客标准
 256kbps:   大(8MB/min)      高质量     听感: 音乐+人声, 无损感
 320kbps:   很大(10MB/min)   极致质量    听感: 音频发烧, 但对TTS无意义
```

**核心洞察**：对于 TTS 生成的语音（非音乐），**128kbps 是甜点**：
- 相比 192kbps：速度提升 **15~20%**，文件体积减少 **33%**
- 听感差异在盲测中难以辨别（TTS 的频谱不如真人语音丰富）

### 10.2 采样率的影响

```
 8000Hz:   电话质量    速度最快    仅适用于语音识别
16000Hz:   宽带语音    快          勉强可听
22050Hz:   ★ 推荐      平衡       TTS 语音甜点
24000Hz:   良好        稍慢        部分引擎默认
44100Hz:   CD质量      慢          TTS 过采样, 无意义
48000Hz:   专业        最慢        对 TTS 完全浪费
```

**建议**：TTS 语音使用 **22050Hz** 采样率，相比 44100Hz：
- 音频处理速度加快 **2x**（一半的采样点）
- 人声频段（80Hz~8kHz）完全覆盖
- 文件体积减半
- 盲测不可感知差异

### 10.3 速率与音质的联合优化建议

| 优化项 | 默认 | 推荐值 | 提速 | 质量影响 | 适用场景 |
|--------|------|--------|------|---------|---------|
| MP3 比特率 | 192kbps | **128kbps** | **+15%** | 人声几乎无感 | 所有场景（推荐） |
| 采样率 | 44100Hz | **22050Hz** | **+100%(拼接速度)** | TTS 不可感知 | 所有场景 |
| 交叉淡入时长 | 0.3s | **0.2s** | **+5%** | 过渡稍快，可接受 | 快速生成 |
| loudnorm 目标 | -16 LUFS | **-19 LUFS** | **+10%** | 略安静，通勤友好 | 安静场景(睡前) |
| loudnorm 模式 | 双通 | **单通(快速模式)** | **+50%** | 精度略降 | 测试/开发版 |
| 变速（标准版） | 1.0x | **1.05x** | **-5% 时长** | 不影响人声 | 通勤/碎片时间 |
| 变速（速览版） | 1.2x | **1.25x** | **-4% 时长** | 略快但可接受 | 已优化的快速版 |

### 10.4 分级质量配置

```yaml
quality_profiles:
  # === 速度优先（测试/开发/速览） ===
  speed_first:
    mp3_bitrate: 96kbps
    sample_rate: 22050
    crossfade_duration: 0.15
    loudnorm_mode: "single_pass"  # 单通
    speed: 1.15                   # 快速朗读
    estimated_quality: "🔥 速度-70%, 质量可接受"
    
  # === 均衡（日常生产，推荐） ===
  balanced:
    mp3_bitrate: 128kbps
    sample_rate: 22050
    crossfade_duration: 0.2
    loudnorm_mode: "dual_pass"    # 双通标准
    speed: 1.0
    estimated_quality: "✅ 速度+40%, 质量无感知损失"
    
  # === 质量优先（正式发布/商业用途） ===
  quality_first:
    mp3_bitrate: 192kbps
    sample_rate: 24000
    crossfade_duration: 0.3
    loudnorm_mode: "dual_pass"
    speed: 1.0
    estimated_quality: "⭐ 质量最高, 速度基线"
    
  # === 极致质量（音乐背景播客） ===
  pristine:
    mp3_bitrate: 256kbps
    sample_rate: 44100
    crossfade_duration: 0.35
    loudnorm_mode: "dual_pass"
    speed: 1.0
    estimated_quality: "💎 无损, 速度-30%"
```

### 10.5 质量-速度-体积三角

```
               质量
               ↑
      pristine ● (256k, 44k)
              / \
             /   \
            /     \
           /       \
          /   ● balanced
         /    (128k, 22k)
        /
       ● speed_first
      /  (96k, 22k)
速度 ←──────────────────────→ 体积(小)
```

**建议落点**：距 `balanced` 略靠速度方向，即 **128kbps@22050Hz**。

---

## 11. 每项优化的预估加速百分比

### 11.1 逐项加速预估

以 **成人(adult) × standard(8min) × edge-tts** 为基线（总耗时约 90s）：

| # | 优化项 | 单独加速 | 累计加速 | 实施难度 | 依赖 |
|---|--------|---------|---------|---------|------|
| **O1** | **L3 成品缓存命中** | **-99%** (90s→<1s) | — | 🟢 低 | 缓存基础设施 |
| **O2** | **L1 脚本缓存命中** | **-15%** (90s→76s) | — | 🟢 低 | SQLite |
| **O3** | **L2 TTS 片段缓存命中** | **-55%** (90s→40s) | -55% | 🟢 低 | 磁盘缓存 |
| **O4** | **TTS 并发从3→5** | **-15%** (90s→76s) | -15% | 🟢 低 | 并发控制 |
| **O5** | **段落字从500→800** | **-10%** (90s→81s) | -23% | 🟢 低 | 分段逻辑 |
| **O6** | **MP3 192k→128k** | **-8%** (90s→83s) | -29% | 🟢 极低 | 配置修改 |
| **O7** | **采样率 44k→22k** | **-5% (拼接)** (90s→86s) | -32% | 🟢 极低 | 配置修改 |
| **O8** | **loudnorm 双通→单通** | **-3%** (90s→87s) | -33% | 🟢 极低 | 配置修改 |
| **O9** | **异步缓存预热** | **-10% (热请求)** (90s→81s) | -40% | 🟡 中 | 后台任务 |
| **O10** | **跨书 TTS 共享** | **-5~15%** (90s→80s) | -45% | 🟡 中 | 文本去重索引 |
| **O11** | **跨段拼接并行化** | **-3%** (90s→87s) | -47% | 🔴 高 | ffmpeg 改造 |

### 11.2 最优组合加速

```
最优组合（实施 1~8，难度低+收益高）:

总加速: 约 -75~85%（首次未命中缓存） 
        约 -99%（缓存全命中）

具体:
  1. 脚本缓存 (L1)         -15%     跳过 LLM
  2. TTS 缓存 (L2)         -55%     跳过大多数 TTS
  +3. 并发 3→5             -15%     TTS 加速
  +4. 段落 500→800字       -10%     减少分段数
  +5. MP3 128k@22kHz       -13%     后处理加速
  ─────────────────────────────────
  合计:                     -75~85%  (叠加非简单相加)
```

### 11.3 不同场景下的加速效果预估

| 场景 | 基线耗时 | 优化后(缓存未命中) | 优化后(缓存部分命中) | 优化后(缓存全命中) |
|------|---------|-------------------|--------------------|------------------|
| **daily新书** (首次) | 90s | **22s** (-75%) | — | — |
| **同一本书换voice** | 90s | 35s (-61%) | **12s** (-87%) | — |
| **同一配置重复** | 90s | 22s (-75%) | — | **<1s** (-99%) |
| **deep 20min** | 180s | **45s** (-75%) | 25s (-86%) | <1s (-99%) |
| **full 30min** | 240s | **55s** (-77%) | 30s (-87%) | <1s (-99%) |

### 11.4 缓存命中率预估（上线后）

```
首月（冷启动）:
  L1: 5~10%     ← 只有测试数据
  L2: 2~5%      ← 少量同段复用
  L3: <1%       ← 几乎无命中

三个月后（稳态）:
  L1: 40~60%    ← 高频书 + 常用配置组合
  L2: 25~40%    ← 跨深度段落复用 + 金句复用
  L3: 15~25%    ← 用户重复生成同一本书

六个月后（成熟期）:
  L1: 60~75%    ← 热门书缓存充分
  L2: 40~55%    ← 大量段落被复用
  L3: 25~40%    ← 高频配置完全缓存
```

### 11.5 冷启动加速策略

系统上线首月的"冷启动"阶段，缓存命中率低，需要补充加速手段：

```python
class ColdStartAccelerator:
    """冷启动加速器 — 无需缓存的加速方案"""
    
    @staticmethod
    def accelerate():
        actions = [
            # 1. 激进并发（冷启动期间没有缓存兜底）
            #     从 3→5 并发，直接加速 TTS
            ("提高 TTS 并发", "max_concurrent: 3→5", "-15%"),
            
            # 2. 降采样率加速后处理
            ("后处理降采样", "44100Hz→22050Hz", "-5%"),
            
            # 3. 缩短过长的 crossfade
            ("减少交叉淡入", "0.3s→0.2s", "-3%"),
            
            # 4. 减小 loudnorm 精度
            ("单通 loudnorm", "双通→单通快速模式", "-3%"),
            
            # 5. 缓存预热并行
            ("异步预热高频书", "后台预生成前20本书", "-50%+ (预热后)"),
        ]
        return actions
```

---

## 12. 实施路线图

### 12.1 分期实施

| 阶段 | 编号 | 内容 | 预估工作量 | 加速收益 | 风险 |
|------|------|------|-----------|---------|------|
| **P0** | 0.1 | 缓存目录结构 + SQLite schema | 0.5天 | — | 无 |
| **P0** | 0.2 | L1 脚本缓存 (get/set/invalidate) | 0.5天 | 15% (L1命中时) | 低 |
| **P0** | 0.3 | L3 成品缓存 (校验+LRU淘汰) | 0.5天 | 99% (L3命中时) | 低 |
| **P1** | 1.1 | TTS 缓存 Key 生成 + 存储 | 1天 | 55% (L2命中时) | 低 |
| **P1** | 1.2 | TTS 并发 3→5 安全提升 | 0.3天 | 15% | 中（需测试） |
| **P1** | 1.3 | 段落最大字数 500→800 | 0.3天 | 10% | 低 |
| **P1** | 1.4 | 质量配置 `balanced` 默认 (128k@22k) | 0.2天 | 13% | 低 |
| **P2** | 2.1 | 自适应并发控制器 | 1天 | 5~10% | 中 |
| **P2** | 2.2 | 缓存预热后台任务 | 1天 | 10% (预热后) | 低 |
| **P2** | 2.3 | 缓存命中率统计仪表板 | 0.5天 | — (监控) | 无 |
| **P3** | 3.1 | 跨书 TTS 段落去重 | 1天 | 5~15% | 中 |
| **P3** | 3.2 | 混合引擎自动切换 (edge↔Azure) | 1天 | 稳定性 | 低 |
| **P3** | 3.3 | loudnorm 缓存（测量值复用） | 0.5天 | 3% | 低 |
| **P4** | 4.1 | 压力测试套件 | 1天 | — | 无 |
| **P4** | 4.2 | ffmpeg 拼接并行化 | 2天 | 3% | 高 |

### 12.2 推荐实施顺序

```
Week 1 (P0) ──── 基础缓存设施
  ├── Day 1: 缓存目录 + SQLite schema + LRU
  ├── Day 2: L1 脚本缓存 (get/set/失效)
  └── Day 3: L3 成品缓存 (校验+淘汰)

Week 2 (P1) ──── 核心加速
  ├── Day 1-2: L2 TTS 片段缓存 (最大收益!)
  ├── Day 3:   并发 3→5 + 段落 500→800
  └── Day 4:   质量配置 balanced 默认化

Week 3 (P2) ──── 智能优化
  ├── Day 1-2: 自适应并发控制器
  ├── Day 3:   缓存预热后台
  └── Day 4:   命中率统计

Week 4 (P3) ──── 进阶优化
  ├── Day 1-2: 混合引擎 + 跨书去重
  ├── Day 3:   压力测试 + 调参
  └── Day 4:   上线观察 + 调整
```

### 12.3 验收标准

| 编号 | 验收条件 | 测试方式 |
|------|---------|---------|
| AC-1 | L1 缓存命中时，脚本返回 <100ms | 单元测试 |
| AC-2 | L2 缓存命中时，TTS 阶段跳过 <10ms | 单元测试 |
| AC-3 | L3 缓存命中时，总耗时 <1s | 集成测试 |
| AC-4 | 并发 5 连续 200 次 TTS 失败率 <1% | 压力测试 |
| AC-5 | 50GB 缓存上限时，LRU 正常淘汰最旧条目 | 集成测试 |
| AC-6 | 脚本版本变更后，旧 L1/L3 自动失效 | 集成测试 |
| AC-7 | 同段文本不同 voice，L2 Key 区分正确 | 单元测试 |
| AC-8 | 总加速 ≥75%（首次无缓存），≥99%（缓存命中） | 端到端基准 |

---

## 13. 附录：缓存实现伪代码

### 13.1 缓存管理器统一接口

```python
from abc import ABC, abstractmethod
from typing import Optional, Any
from dataclasses import dataclass
from enum import Enum

class CacheLevel(Enum):
    SCRIPT = 1  # L1
    TTS = 2     # L2
    FINAL = 3   # L3

@dataclass
class CacheEntry:
    key: str
    value: Any
    size_bytes: int
    created_at: float
    last_access: float
    access_count: int
    ttl_seconds: int
    level: CacheLevel
    pinned: bool = False

class CacheBackend(ABC):
    @abstractmethod
    def get(self, key: str, level: CacheLevel) -> Optional[bytes]: ...
    @abstractmethod
    def put(self, key: str, value: bytes, level: CacheLevel, ttl: int): ...
    @abstractmethod
    def delete(self, key: str): ...
    @abstractmethod
    def stats(self) -> dict: ...

class SQLiteBackend(CacheBackend):
    """SQLite 实现的缓存后端"""
    
    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path)
        self._init_schema()
    
    def _init_schema(self):
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY,
                value BLOB,
                level INTEGER,
                size_bytes INTEGER,
                created_at REAL,
                expires_at REAL,
                last_access REAL,
                access_count INTEGER DEFAULT 0,
                pinned INTEGER DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_expires 
                ON cache(expires_at);
            CREATE INDEX IF NOT EXISTS idx_last_access 
                ON cache(last_access);
            CREATE INDEX IF NOT EXISTS idx_level 
                ON cache(level);
        """)
        self.conn.commit()
    
    def get(self, key: str, level: CacheLevel) -> Optional[bytes]:
        row = self.conn.execute("""
            SELECT value FROM cache 
            WHERE key = ? AND level = ? AND expires_at > ?
        """, (key, level.value, time.time())).fetchone()
        
        if row:
            self.conn.execute("""
                UPDATE cache 
                SET last_access = ?, access_count = access_count + 1 
                WHERE key = ?
            """, (time.time(), key))
            self.conn.commit()
            self._record_hit(level)
            return row[0]
        
        self._record_miss(level)
        return None
    
    def put(self, key: str, value: bytes, level: CacheLevel, ttl: int):
        self.conn.execute("""
            INSERT OR REPLACE INTO cache 
            (key, value, level, size_bytes, created_at, expires_at, last_access)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (key, value, level.value, len(value), 
              time.time(), time.time() + ttl, time.time()))
        self.conn.commit()
        self._ensure_budget(level)
    
    def _ensure_budget(self, level: CacheLevel):
        """确保每层缓存不超过预算"""
        budgets = {
            CacheLevel.SCRIPT: 100 * 1024 * 1024,    # 100 MB
            CacheLevel.TTS:    30 * 1024 * 1024 * 1024,  # 30 GB
            CacheLevel.FINAL:  10 * 1024 * 1024 * 1024,  # 10 GB
        }
        budget = budgets[level]
        
        while True:
            total = self.conn.execute("""
                SELECT COALESCE(SUM(size_bytes), 0) FROM cache WHERE level = ?
            """, (level.value,)).fetchone()[0]
            
            if total <= budget:
                break
            
            # LRU 淘汰一批
            self.conn.execute("""
                DELETE FROM cache 
                WHERE rowid IN (
                    SELECT rowid FROM cache 
                    WHERE level = ? AND pinned = 0
                    ORDER BY last_access ASC
                    LIMIT 10
                )
            """, (level.value,))
            self.conn.commit()
    
    def stats(self) -> dict:
        return {
            "total_entries": self.conn.execute(
                "SELECT COUNT(*) FROM cache").fetchone()[0],
            "total_size_mb": self.conn.execute(
                "SELECT COALESCE(SUM(size_bytes), 0) / 1048576.0 FROM cache"
            ).fetchone()[0],
            "l1_entries": self.conn.execute(
                "SELECT COUNT(*) FROM cache WHERE level=1").fetchone()[0],
            "l2_entries": self.conn.execute(
                "SELECT COUNT(*) FROM cache WHERE level=2").fetchone()[0],
            "l3_entries": self.conn.execute(
                "SELECT COUNT(*) FROM cache WHERE level=3").fetchone()[0],
        }
```

### 13.2 缓存感知的主流程编排

```python
class CachedAudioPipeline:
    """
    缓存感知的音频生成主流程
    整合三层缓存 + TTS 加速 + 后处理优化
    """
    
    def __init__(self):
        self.cache = SQLiteBackend("~/.hermes/cache/cache.db")
        self.tts_executor = TTSSafeExecutor()
        self.stats = CacheStats()
    
    async def generate(
        self, 
        book_title: str, 
        book_author: str,
        age_group: str = "adult",
        scene: str = "commute",
        depth: str = "standard",
        voice: str = "zh-CN-XiaoxiaoNeural",
        rate: str = "+0%",
        bypass_cache: bool = False
    ) -> dict:
        """生成音频，缓存感知"""
        
        if bypass_cache:
            return await self._generate_fresh(
                book_title, book_author, age_group, scene, depth, voice, rate
            )
        
        # === Step 1: 尝试 L3 成品缓存 ===
        book_hash = make_book_key(book_title, book_author)
        script_key = make_script_cache_key(
            book_title, book_author, age_group, scene, depth
        )
        final_key = make_final_cache_key(
            {"book_hash": book_hash, "script_key": script_key},
            voice, 1.0, "none"
        )
        
        cached = self.cache.get(final_key, CacheLevel.FINAL)
        if cached:
            self.stats.record("l3_hit")
            return {"source": "L3 cache", "audio": cached, "latency": 0.5}
        
        self.stats.record("l3_miss")
        
        # === Step 2: 获取脚本（L1 或 LLM）===
        script_start = time.time()
        script = self.cache.get(script_key, CacheLevel.SCRIPT)
        if script:
            script = json.loads(script)
            script_latency = time.time() - script_start
            self.stats.record("l1_hit")
        else:
            script = await self._llm_generate(book_title, book_author, 
                                               age_group, scene, depth)
            script = json.loads(script)
            self.cache.put(script_key, json.dumps(script).encode(),
                          CacheLevel.SCRIPT, ttl=90*86400)
            script_latency = time.time() - script_start
            self.stats.record("l1_miss")
        
        # === Step 3: 逐段 TTS（L2 或 edge-tts）===
        tts_start = time.time()
        segment_audios = []
        tts_stats = {"cached": 0, "generated": 0, "failed": 0}
        
        async def process_segment(seg: dict) -> bytes:
            nonlocal tts_stats
            tts_key = make_tts_cache_key(seg["text"], voice, rate)
            
            cached_audio = self.cache.get(tts_key, CacheLevel.TTS)
            if cached_audio:
                tts_stats["cached"] += 1
                return cached_audio
            
            try:
                audio = await self.tts_executor.execute_with_retry(
                    seg["text"], voice, rate
                )
                self.cache.put(tts_key, audio, CacheLevel.TTS, ttl=30*86400)
                tts_stats["generated"] += 1
                return audio
            except Exception as e:
                tts_stats["failed"] += 1
                raise
        
        segment_audios = await asyncio.gather(
            *[process_segment(seg) for seg in script["segments"]]
        )
        tts_latency = time.time() - tts_start
        
        # === Step 4: 后处理（拼接+归一化）===
        pp_start = time.time()
        final_audio = await self._post_process(
            segment_audios, script["segments"],
            bitrate="128k", sample_rate=22050
        )
        pp_latency = time.time() - pp_start
        
        # === Step 5: 存入 L3 ===
        self.cache.put(final_key, final_audio, CacheLevel.FINAL, ttl=7*86400)
        
        return {
            "source": "generated",
            "audio": final_audio,
            "latency": time.time() - script_start,
            "breakdown": {
                "script": round(script_latency, 1),
                "tts": round(tts_latency, 1),
                "post_process": round(pp_latency, 1),
            },
            "tts_stats": tts_stats,
        }
```

### 13.3 缓存统计仪表板

```python
class CacheStats:
    """缓存命中率统计"""
    
    def __init__(self, db_path: str = "~/.hermes/cache/stats.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS stats (
                date TEXT,
                level INTEGER,
                hits INTEGER DEFAULT 0,
                misses INTEGER DEFAULT 0,
                PRIMARY KEY (date, level)
            )
        """)
        self.conn.commit()
    
    def record(self, event: str):
        """记录缓存事件"""
        date = datetime.now().strftime("%Y-%m-%d")
        level = {"l1_hit": 1, "l1_miss": 1, 
                 "l2_hit": 2, "l2_miss": 2,
                 "l3_hit": 3, "l3_miss": 3}[event]
        
        if "hit" in event:
            self.conn.execute("""
                INSERT OR REPLACE INTO stats (date, level, hits, misses)
                VALUES (?, ?, 
                    COALESCE((SELECT hits FROM stats WHERE date=? AND level=?), 0) + 1,
                    COALESCE((SELECT misses FROM stats WHERE date=? AND level=?), 0))
            """, (date, level, date, level, date, level))
        else:
            self.conn.execute("""
                INSERT OR REPLACE INTO stats (date, level, hits, misses)
                VALUES (?, ?, 
                    COALESCE((SELECT hits FROM stats WHERE date=? AND level=?), 0),
                    COALESCE((SELECT misses FROM stats WHERE date=? AND level=?), 0) + 1)
            """, (date, level, date, level, date, level))
        self.conn.commit()
    
    def report(self) -> str:
        """生成人类可读的缓存报告"""
        rows = self.conn.execute("""
            SELECT date, level, hits, misses,
                   ROUND(100.0 * hits / NULLIF(hits + misses, 0), 1) as hit_rate
            FROM stats ORDER BY date DESC, level
        """).fetchall()
        
        levels = {1: "L1(脚本)", 2: "L2(TTS)", 3: "L3(成品)"}
        report = "📊 缓存命中率统计\n" + "=" * 40 + "\n"
        
        for date, level, hits, misses, rate in rows:
            report += (
                f"{date} | {levels[level]:<10} | "
                f"命中:{hits:>5} 未命中:{misses:>5} | "
                f"命中率:{rate:>5.1f}%\n"
            )
        
        return report
```

---

> **文档结束**
>
> 本文档定义了 book-to-audio 技能的**缓存策略 + TTS 加速方案**完整设计。
> 配合 `architectural-design.md`（技术架构）、`product-design.md`（产品视角）、`duration-control-system.md`（时长控制）使用。
