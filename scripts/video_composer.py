#!/usr/bin/env python3
"""bookmadebook 视频合成器 —— 讲书音频 → 实景动态视频

设计原则（效果先行，2026-08-07 用户确认）：
- 实景写实照片（Unsplash 免费图库），不用 AI 生图
- 同主题连贯画面（如沙漠星空系列），避免场景跳跃
- 交叉溶解过渡（xfade 1.5s），画面平滑流动
- 文字只保留金句 + 书名，淡入淡出
- Ken Burns 缓慢缩放（zoompan），动态不呆板

用法:
    python video_composer.py --script 讲书稿.txt --audio 音频.mp3 --output out.mp4
    python video_composer.py --script 讲书稿.txt --audio 音频.mp3 --theme desert --output out.mp4

主题（--theme）:
    desert    沙漠星空（暖橙→蓝调→夜空，昼夜渐变）
    forest    森林（绿→深绿，静谧）
    ocean     海洋（蓝→深蓝，辽阔）
"""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path
_ORIG_CWD = os.getcwd()
os.chdir(Path(__file__).parent)
import sys
import tempfile
from pathlib import Path
import numpy as np

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

W, H = 1080, 1920          # 竖版 9:16
ZOOM_W, ZOOM_H = 540, 960  # zoompan 低分辨率，输出前再放大
FPS = 25
XFADE_DUR = 1.5             # 交叉溶解时长
FONT_BOLD = "../assets/fonts/msyhbd.ttc"
FONT_REG = "../assets/fonts/msyh.ttc"

# 主题色板（与场景主题联动，Step 5 完整接入）
THEME_PALETTES = {
    "palace":    {"accent": "0xC9A063", "title_font": "serif"},
    "desert":    {"accent": "0xD8B04A", "title_font": "sans"},
    "forest":    {"accent": "0x8FBC8F", "title_font": "sans"},
    "ocean":     {"accent": "0x58C6F5", "title_font": "sans"},
    "sunrise":   {"accent": "0xE8933F", "title_font": "sans"},
    "starry":    {"accent": "0x9B7EDE", "title_font": "sans"},
    "rain":      {"accent": "0xB23A48", "title_font": "sans"},
    "library":   {"accent": "0xC9A063", "title_font": "serif"},
    "warm_home": {"accent": "0xE0A899", "title_font": "sans"},
    "snow":      {"accent": "0xA8C6E0", "title_font": "sans"},
    "tech_city": {"accent": "0x58C6F5", "title_font": "sans"},
    "temple":    {"accent": "0xC9A063", "title_font": "serif"},
}

# 主题 → 实景图 URL（Unsplash 免费图库，同主题相近画面）
THEMES = {
    "gufeng": [  # 古风：苏州园林/汉服/茶道/古籍（2026-08-21 用户反馈"画面与内容严重不符"后新增）
        "https://images.unsplash.com/photo-1558888401-5e4f3c5d9c3c?w=2160&q=80",
        "https://images.unsplash.com/photo-1567055383923-c4e2f3c0b6a0?w=2160&q=80",
    ],
    "desert": [  # 沙漠星空：黄昏→蓝调→夜空 昼夜渐变
        "https://images.unsplash.com/photo-1542401886-65d6c61db217?w=2160&q=80",
        "https://images.unsplash.com/photo-1509395176047-4a66953fd231?w=2160&q=80",
        "https://images.unsplash.com/photo-1547234935-80c7145ec969?w=2160&q=80",
        "https://images.unsplash.com/photo-1473580044384-7ba9967e16a0?w=2160&q=80",
        "https://images.unsplash.com/photo-1419833173245-f59e1b93f9ee?w=2160&q=80",
        "https://images.unsplash.com/photo-1502134249126-9f3755a50d78?w=2160&q=80",
    ],
    "forest": [
        "https://images.unsplash.com/photo-1441974231531-c6227db76b6e?w=2160&q=80",
        "https://images.unsplash.com/photo-1473448912268-2022ce9509d8?w=2160&q=80",
        "https://images.unsplash.com/photo-1425913397330-cf8af2ff40a1?w=2160&q=80",
        "https://images.unsplash.com/photo-1448375240586-882707db888b?w=2160&q=80",
    ],
    "ocean": [
        "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=2160&q=80",
        "https://images.unsplash.com/photo-1518837695005-2083093ee35b?w=2160&q=80",
        "https://images.unsplash.com/photo-1439405326854-014607f694d7?w=2160&q=80",
        "https://images.unsplash.com/photo-1505142468610-359e7d316be0?w=2160&q=80",
    ],
}


def download_images(theme: str, tmpdir: Path) -> list[Path]:
    """下载主题实景图，竖版裁剪"""
    urls = THEMES.get(theme, THEMES["desert"])
    paths = []
    for i, url in enumerate(urls):
        raw = tmpdir / f"raw_{i}.jpg"
        v = tmpdir / f"img_{i}.jpg"
        try:
            subprocess.run(["curl", "-sL", "-o", str(raw), url],
                           check=True, timeout=60, capture_output=True)
            if HAS_PIL and raw.stat().st_size > 10000:
                from PIL import Image as _Img
                im = _Img.open(raw).convert("RGB")
                w, h = im.size
                target_ratio = H / W
                cur_ratio = h / w
                if cur_ratio > target_ratio:
                    new_h = int(w * target_ratio)
                    top = (h - new_h) // 2
                    im = im.crop((0, top, w, top + new_h))
                else:
                    new_w = int(h / target_ratio)
                    left = (w - new_w) // 2
                    im = im.crop((left, 0, left + new_w, h))
                im = im.resize((W, H), _Img.LANCZOS)
                im.save(v, quality=92)
                paths.append(v)
        except Exception:
            continue
    return paths


def extract_quotes(script_text: str) -> list[str]:
    """从讲书稿提取金句（【金句】标记，优先取引号内本体）"""
    quotes = []
    for m in re.finditer(r"【金句】\s*([^【】\n]{8,120})", script_text):
        q = m.group(1).strip()
        # 优先取「」引号内的内容（金句本体）
        inner = re.findall(r"「([^「」]{6,80})」", q)
        if inner:
            q = inner[-1]  # 取最后一个引号内容
        q = q.strip().strip("「」\"")
        q = re.split(r"[。！？]", q)[0].strip()
        if 6 <= len(q) <= 40 and q not in quotes:
            quotes.append(q)
    return quotes[:6]  # 最多6句（2026-08-18：4→6，开篇提前+加密）


from functools import lru_cache

@lru_cache(maxsize=256)
def _image_is_1080x1920(img) -> bool:
    """场景库输出 1080×1920 时跳过归一化 scale/crop。带缓存（同一图多次调用不重复探测）。
    入参可能是 SceneSegment 对象，需先转 str 才可哈希。"""
    try:
        img = str(img)
    except Exception:
        return False
    try:
        if HAS_PIL:
            with Image.open(str(img)) as im:
                return im.size == (W, H)
    except Exception:
        pass
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x",
             str(img)],
            capture_output=True, text=True, timeout=10)
        w, h = r.stdout.strip().split("x")
        return int(w) == W and int(h) == H
    except Exception:
        return False


def read_audio_chapters(audio: str) -> list[float]:
    """读取 MP3 ID3 CHAP 章节起始时间；无章节/读取失败返回空列表。"""
    if not audio:
        return []
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_chapters", "-of", "json",
             str(audio)],
            capture_output=True, timeout=30)
        if r.returncode != 0:
            return []
        data = json.loads(r.stdout.decode("utf-8", errors="replace") or "{}")
        starts = []
        for ch in data.get("chapters", []):
            try:
                start = float(ch.get("start_time"))
            except (TypeError, ValueError):
                continue
            if start >= 0:
                starts.append(start)
        starts.sort()
        return starts
    except Exception:
        return []


def _fallback_chapter_times(chapters: list, script_text: str,
                            audio_dur: float) -> list:
    """无 CHAP 时按标题字符位置估算章节时间。"""
    audio_dur_chars = len(script_text) or 1
    times = []
    char_cursor = 0
    for ci, ch in enumerate(chapters):
        idx = script_text.find(ch, char_cursor)
        if idx >= 0:
            times.append(audio_dur * idx / audio_dur_chars)
            char_cursor = max(char_cursor, idx + len(ch))
        else:
            times.append(audio_dur * ci / len(chapters))
    return times


def _fallback_quote_times(quotes: list, audio_dur: float) -> list:
    """无 CHAP 时保留后段均布逻辑。"""
    if not quotes:
        return []
    quote_zone_start = audio_dur * 0.3
    quote_zone = audio_dur * 0.65
    return [quote_zone_start + qi * (quote_zone / len(quotes))
            for qi in range(len(quotes))]


def _quote_times(quotes: list, script_text: str,
                 audio_chapter_starts: list, audio_dur: float) -> list:
    """金句时间轴：按金句在讲书稿中的字符位置比例映射到音频时间轴。

    不能直接取前 N 个 CHAP 起点——音频 CHAP 数量 = 分段数（可远大于金句数），
    前 N 个全堆在开头（朱元璋 10min 实测：前4 CHAP=0/6.9/48.6/49.1s）。
    也不用 CHAP 取整——CHAP 后半段稀疏会再次聚集（257/262/262s）。
    线性映射（稿中位置比例 × 总时长）最贴近金句实际被念到的时刻。
    """
    fb = _fallback_quote_times(quotes, audio_dur)
    if not quotes:
        return []
    if not script_text:
        return fb
    n_chars = len(script_text)
    out = []
    for qi, q in enumerate(quotes):
        qtext = q.strip("「」 ")
        # 前缀匹配（抗标点/句号差异），取前12字定位
        idx = script_text.find(qtext[:12]) if len(qtext) >= 4 else -1
        if idx < 0:
            out.append(fb[qi])
            continue
        t = audio_dur * idx / max(n_chars, 1)
        # 2026-08-18 用户反馈"金句出现晚且少"：第一句金句强制提前
        # 正文前有 38s 开篇（可灵钩子），故首句金句须在正文内 ≤22s
        # （完整视频 38+22=60s 内可见，用户留存关键区）
        # 2026-08-30 再前压：首句金句 ≤12s（60s 留存竞争加剧，3s 判定后
        # 第一个记忆点要尽快出现，否则前 60s 无字卡截图点）
        if qi == 0:
            t = min(t, 12.0)
        out.append(t)
    return out


def _clip_display_start(start, audio_dur: float) -> float:
    """确保淡入区间不会落在音频结束之后。"""
    if audio_dur <= 0:
        return 0.0
    return max(0.0, min(float(start), audio_dur - 1.0))


def resolve_video_items(items: list) -> list:
    """视频真实化：优先使用 <theme>/video/*.mp4 实拍素材。
    输入 [(img, dur)] → 输出 [(path, dur, kind)]，kind ∈ {"image","video"}。
    视频文件充足（≥段数）按顺序轮流取用；不足时均匀间隔插入视频段，
    其余回退静态图——避免单视频被全部段循环复用导致画面严重重复（2026-09-02 修复）。
    """
    out = [None] * len(items)
    groups = {}
    for i, item in enumerate(items):
        if len(item) >= 3:
            out[i] = item  # 已解析，幂等
            continue
        img, dur = item
        vdir = Path(img).parent / "video"
        key = str(vdir)
        if key not in groups:
            groups[key] = {"vids": sorted(vdir.glob("*.mp4")) if vdir.is_dir() else [],
                           "segs": []}
        groups[key]["segs"].append((i, img, dur))
    for g in groups.values():
        vids, segs = g["vids"], g["segs"]
        n = len(segs)
        if not vids:
            for i, img, dur in segs:
                out[i] = (img, dur, "image")
            continue
        if len(vids) >= n:
            for k, (i, img, dur) in enumerate(segs):
                out[i] = (vids[k % len(vids)], dur, "video")
            continue
        # 视频不足：均匀间隔插入（同素材间隔 ≥4 段，其余回退静态图）
        k_video = min(n, max(len(vids), n // 5))
        step = n / k_video
        used = set()
        for k in range(k_video):
            pos = min(n - 1, int(round(k * step)))
            i, img, dur = segs[pos]
            out[i] = (vids[k % len(vids)], dur, "video")
            used.add(pos)
        for k, (i, img, dur) in enumerate(segs):
            if k not in used:
                out[i] = (img, dur, "image")
    return out


# ── 情绪化调色（2026-09-02 引入）──
# 按章节【情绪】标记占比切滤镜：低沉/紧张/神秘→冷暗；温暖/开心/激昂→暖亮；其余中性
EMOTION_FILTERS = {
    "cold": "eq=brightness=-0.02:saturation=0.92,colorbalance=bs=0.06:bm=0.03",
    "warm": "eq=brightness=0.02:saturation=1.06,colorbalance=rs=0.05:gs=0.02",
    "neutral": "",
}
EMOTION_KEYWORDS = {
    "cold": ["低沉", "悲伤", "压抑", "愤怒", "紧张", "神秘", "疑惑", "低落", "阴郁", "灰暗"],
    "warm": ["温暖", "温柔", "感动", "开心", "激昂", "坚定", "感慨", "惊喜", "明亮", "希望"],
}

# 备主题池安全下限（2026-09-10 撒哈拉验收打回）：备主题池过小时，--alt-theme
# 每个周期都从同一小池取段 → 成片出现可见重复周期（重复周期 ≈ 池段数 × 备主题出现间隔）。
# 4 段池 + 每 30s 出现一次 = 120s 周期（调度实测 240/360/480/600s 四帧像素级相同）。
# 低于该值只 WARN 不阻断（用户可能故意用小池），并给出 --alt-theme none 的替代建议。
ALT_POOL_MIN = 10
ALT_OPEN_CHUNKS = 4   # 开篇 window 等分块数（主/备交替）
ALT_TAIL_CHUNKS = 4   # window 之后每 4 块插 1 块备主题（备主题占比 1/4）

# xfade 转场池（2026-09-02：按段轮换，章节交界强制 fadeblack 1s 黑场）
XFADE_POOL = ["fadeblack", "smoothleft", "circleopen"]
CHAPTER_XFADE_DUR = 1.0


def _chapter_texts(script_text: str, chapters: list) -> list:
    """按章节切分讲书稿文本：优先【场景】标记位置，其次 ## 标题，兜底整篇。"""
    if not chapters:
        return []
    import scene_selector as ss
    marked = ss.parse_scene_markers(script_text)
    if marked:
        segs, _ = ss.split_by_positions(script_text, marked)
        if len(segs) == len(chapters):
            return segs
    texts, cur = [], []
    for ln in script_text.splitlines():
        if ln.lstrip().startswith("##") and cur:
            texts.append("\n".join(cur))
            cur = []
        cur.append(ln)
    if cur:
        texts.append("\n".join(cur))
    if len(texts) == len(chapters):
        return texts
    return [script_text] * len(chapters)


def chapter_emotion_filters(script_text: str, chapters: list) -> list:
    """每章【情绪】标记投票 → 调色滤镜（长度=len(chapters)，中性返回空串）。
    只统计标记行（避免正文关键词误配）；cold（低沉/悲伤等强情绪）加权 1.5。"""
    texts = _chapter_texts(script_text, chapters)
    out = []
    for t in texts:
        cnt = {"cold": 0, "warm": 0}
        for m in re.finditer(r"【情绪[:：]\s*([^】]{1,12})】", t):
            name = m.group(1)
            for grp, kws in EMOTION_KEYWORDS.items():
                if any(kw in name for kw in kws):
                    cnt[grp] += 1
                    break
        cnt["cold"] = int(cnt["cold"] * 1.5)
        if cnt["cold"] > cnt["warm"]:
            out.append(EMOTION_FILTERS["cold"])
        elif cnt["warm"] > cnt["cold"]:
            out.append(EMOTION_FILTERS["warm"])
        else:
            out.append(EMOTION_FILTERS["neutral"])
    return out


def _emotion_vote(text: str) -> str:
    """单文本块【情绪】标记投票 → 调色滤镜（与 chapter_emotion_filters 同规则）。"""
    if not text:
        return EMOTION_FILTERS["neutral"]
    cnt = {"cold": 0, "warm": 0}
    for m in re.finditer(r"【情绪[:：]\s*([^】]{1,12})】", text):
        name = m.group(1)
        for grp, kws in EMOTION_KEYWORDS.items():
            if any(kw in name for kw in kws):
                cnt[grp] += 1
                break
    cnt["cold"] = int(cnt["cold"] * 1.5)
    if cnt["cold"] > cnt["warm"]:
        return EMOTION_FILTERS["cold"]
    if cnt["warm"] > cnt["cold"]:
        return EMOTION_FILTERS["warm"]
    return EMOTION_FILTERS["neutral"]


def _group_emotion_filters(script_text: str, chapters: list,
                           segs: list, n_groups: int) -> list:
    """纯视频逐分组情绪滤镜（长度=n_groups，按分组 chapter_idx 索引）。

    常规稿（场景分组数=## 章节数）直接复用 chapter_emotion_filters；
    稿首有 ## 前的序章段（如《岳飞传》开场 palace 死牢 53s）时 plan 分组
    比 ## 章节多 1，chapter_idx 不能当 chapters 下标用——按 ## 标题把文本
    切成块（含稿首前缀块），用分组标题对齐取该块的情绪投票，避免越界与
    错配（2026-09-08 岳飞传合成 IndexError 修复）。"""
    base = chapter_emotion_filters(script_text, chapters)
    if n_groups <= len(base):
        return base
    blocks, cur = [], []
    for ln in script_text.splitlines():
        if ln.lstrip().startswith("##") and cur:
            blocks.append("\n".join(cur))
            cur = []
        cur.append(ln)
    if cur:
        blocks.append("\n".join(cur))
    title_of = []
    for b in blocks:
        t = ""
        for ln in b.splitlines():
            if ln.lstrip().startswith("##"):
                t = re.sub(r"^#+\s*", "", ln).strip()
                break
        title_of.append(t)
    f_by_title = {t: _emotion_vote(b) for t, b in zip(title_of, blocks) if t}
    by_idx = {}
    for g in range(n_groups):
        seg = next((s for s in segs if getattr(s, "chapter_idx", -1) == g), None)
        title = (getattr(seg, "chapter_title", "") or "").strip()
        if not title or title.startswith("第") and "部分" in title:
            # 序章/无标题分组 → 落在首个无 ## 前缀块（或最近前置块）
            f = by_idx.get(g) or _emotion_vote(blocks[0] if blocks else "")
        else:
            f = f_by_title.get(title) or (base[g] if g < len(base) else "")
        by_idx[g] = f
    return [by_idx.get(g, "") for g in range(n_groups)]


def _item_emotion_filters(script_text: str, chapters: list, seg_chapter: list,
                          items_per_seg: list) -> list:
    """逐 item 情绪滤镜：item 按章节内字符位置就近取【情绪】标记（段落级）。
    仅段数=章节数（标记驱动）时启用，否则回退章节级。"""
    n = len(seg_chapter)
    if len(items_per_seg) != len(chapters) or n == 0:
        ch_filters = chapter_emotion_filters(script_text, chapters)
        return [ch_filters[seg_chapter[i]] if seg_chapter
                and seg_chapter[i] < len(ch_filters) else ""
                for i in range(n)]
    texts = _chapter_texts(script_text, chapters)
    marks = []
    for t in texts:
        ms = []
        for m in re.finditer(r"【情绪[:：]\s*([^】]{1,12})】", t):
            g = None
            for grp, kws in EMOTION_KEYWORDS.items():
                if any(kw in m.group(1) for kw in kws):
                    g = grp
                    break
            ms.append((m.start(), g))
        marks.append(ms)
    counters = [0] * len(items_per_seg)
    out = []
    for i in range(n):
        seg_i = seg_chapter[i]
        t = texts[seg_i] if seg_i < len(texts) else ""
        frac = counters[seg_i] / max(items_per_seg[seg_i], 1)
        counters[seg_i] += 1
        char_pos = int(frac * len(t))
        group = None
        for pos, grp in (marks[seg_i] if seg_i < len(marks) else []):
            if pos <= char_pos:
                group = grp
            else:
                break
        out.append(EMOTION_FILTERS.get(group or "neutral", ""))
    return out


def _chapter_bg_images(plan, n_chapters: int) -> list:
    """每章章节卡的背景图：优先章节首帧场景图；段数与章节数不符时从全部素材均取。"""
    bgs = []
    segs = getattr(plan, "segments", [])
    if len(segs) == n_chapters:
        for ci, seg in enumerate(segs):
            imgs = getattr(seg, "images", []) or []
            # 同主题多章时 images 列表相同，按章节号错位取图避免背景雷同
            bgs.append(str(imgs[ci % len(imgs)]) if imgs else "")
        return bgs
    pool = []
    for seg in segs:
        pool += [str(p) for p in getattr(seg, "images", []) or []]
    if not pool:
        return [""] * n_chapters
    for ci in range(n_chapters):
        bgs.append(pool[min(ci * len(pool) // max(n_chapters, 1), len(pool) - 1)])
    return bgs


_VID_PROBE_CACHE = {}


def _probe_video_dur(path) -> float:
    """ffprobe 取视频时长（秒），失败返回 0；同素材多次探测走缓存。"""
    key = str(path)
    if key in _VID_PROBE_CACHE:
        return _VID_PROBE_CACHE[key]
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=20)
        dur = float(r.stdout.strip() or 0)
    except Exception:
        dur = 0.0
    _VID_PROBE_CACHE[key] = dur
    return dur


def _clip_motion(path, samples: int = 4) -> float:
    """快速运动量估计：1s 间隔抽 samples+1 帧，相邻帧**逐像素灰度差均值**。

    用于纯视频选材——优先"有运动镜头"（2026-09-02 素材铁律），
    避免选中近乎静止的室内/长焦段导致画面像静态图。结果按素材缓存。

    2026-09-07 修复：原实现用整体亮度均值差（sum(px)/len），对暖色调画面
    明暗微变（烛火闪烁）误报高运动，对内容真实平移（镜头横移/走动）漏报——
    实测 04.mp4(像素差13.6%最动感) 仅 0.71 分、07.mp4(3.6%近乎静止) 反得 3.94 最高分，
    导致选材优先选中静止素材（用户反馈"画面太慢"）。改为 36×64 逐像素差均值，
    与人工目检/帧差实测一致（动感 04/15 高分、静止 07/11/14 低分）。
    """
    key = (str(path), samples)
    if key in _VID_PROBE_CACHE:
        return _VID_PROBE_CACHE[key]
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lb_mot_") as td:
        tmpl = str(Path(td) / "f_%02d.png")
        try:
            r = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(path),
                 "-vf", "fps=1,scale=36:64", "-frames:v", str(samples + 1), tmpl],
                capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                _VID_PROBE_CACHE[key] = 0.0
                return 0.0
        except Exception:
            _VID_PROBE_CACHE[key] = 0.0
            return 0.0
        grays = []
        for i in range(1, samples + 2):
            p = Path(td) / f"f_{i:02d}.png"
            if p.exists():
                try:
                    im = Image.open(p).convert("L")
                    grays.append(np.asarray(im, dtype=np.float32))
                except Exception:
                    pass
        if len(grays) < 2:
            _VID_PROBE_CACHE[key] = 0.0
            return 0.0
        diffs = [float(np.abs(grays[i] - grays[i - 1]).mean()) for i in range(1, len(grays))]
        _VID_PROBE_CACHE[key] = sum(diffs) / len(diffs)
        return _VID_PROBE_CACHE[key]


def _split_long_segments(plan, audio_dur: float, clip: float = 10.0):
    """长段自动子段化（2026-09-02 纯视频默认后新增，仅长片 >90s 调用）：
    长章按 ~clip 秒拆成子段，避免"一章 100s 只循环同一段素材"的画面重复。
    子段继承原章 chapter_idx，供章卡/黑场边界/情绪滤镜正确归属。
    clip 默认 10s（2026-09-09 校准）：真实视频镜头节奏 5-12s；配合
    _pure_video_items 放开 dur≥段长过滤后，素材池内 6-20s 短视频全部入池
    轮转，10min 片 ~70 镜头 × 33 段素材 → 每段约用 2 次，画面接近
    "纪录片镜头拼接"而非"单视频循环铺满"（旧 clip=20 时素材需 ≥21.2s，
    33 段里仅 3 段够长，成片退化成 3-4 画面轮播）。"""
    import scene_selector
    segs = list(getattr(plan, "segments", []))
    if not segs:
        return plan
    new_segs = []
    for ci, seg in enumerate(segs):
        dur = max(0.5, float(seg.end - seg.start))
        n = max(1, int(dur / clip + 0.999))
        if n == 1:
            setattr(seg, "chapter_idx", ci)
            new_segs.append(seg)
            continue
        step = dur / n
        for k in range(n):
            sub = scene_selector.SceneSegment(
                theme=seg.theme,
                start=seg.start + k * step,
                end=seg.start + (k + 1) * step if k < n - 1 else seg.end,
                chapter_title=seg.chapter_title,
            )
            setattr(sub, "chapter_idx", ci)
            new_segs.append(sub)
    plan.segments = new_segs
    return plan



def _apply_alt_theme(plan, main_theme: str, alt_theme: str, window: float = 60.0,
                     open_chunks: int = ALT_OPEN_CHUNKS,
                     tail_chunks: int = ALT_TAIL_CHUNKS,
                     chapter_times: list | None = None):
    """开篇双主题交替（2026-09-10 新增，--alt-theme 启用）：

    - 开篇 window 秒按 open_chunks 等分，主/备主题交替（保证前 60s ≥2 次切换）；
    - window 之后每 window/2 秒一块，每 tail_chunks 块插入 1 块备主题
      （约 1/tail_chunks 占比，避免整片单一主题"画面无切换"）。
    按主题时间轴切分既有 plan 段，继承 chapter_idx/chapter_title，
    不影响章节卡、情绪调色与金句排程。
    """
    import scene_selector as ss
    segs = list(getattr(plan, "segments", []))
    if not segs or not alt_theme or alt_theme == main_theme:
        return plan
    total = max(float(s.end) for s in segs)
    w = max(8.0, float(window))
    tl = []  # [(start, end, theme)]
    ch = w / max(2, open_chunks)
    for k in range(max(2, open_chunks)):
        tl.append((k * ch, (k + 1) * ch,
                   main_theme if k % 2 == 0 else alt_theme))
    if total > w:
        slot = max(6.0, (w / 2.0) / max(1, tail_chunks))
        t, k = w, 0
        while t < total - 1e-6:
            th = alt_theme if (k % max(2, tail_chunks) == max(2, tail_chunks) - 1) else main_theme
            tl.append((t, min(total, t + slot), th))
            t += slot
            k += 1
    # 章节归属：单主题 manual 模式的 plan 只有 1 段，chapter_idx 全 0 →
    # 章节黑场（fadeblack）与逐章情绪调色会失效。这里按 ## 标题字符比例算出
    # 章节时间轴，把每个子段归属到所在章节（与章节卡排程同一时间源，边界一致）。
    ch_times = []
    if chapter_times:
        ch_times = list(chapter_times)
    new = []
    for s in segs:
        for a, b, th in tl:
            st, en = max(a, s.start), min(b, s.end)
            if en - st < 0.05:
                continue
            sub = ss.SceneSegment(theme=th, start=st, end=en,
                                  chapter_title=s.chapter_title)
            setattr(sub, "chapter_idx", getattr(s, "chapter_idx", 0))
            new.append(sub)
    new.sort(key=lambda x: x.start)
    plan.segments = new
    return plan



def _assign_chapter_idx_by_time(plan, chapter_times: list) -> None:
    """按章节时间轴给子段重新归属 chapter_idx（子段化之后调用）。

    manual/alt-theme 单主题模式的 plan 只有 1 段，_split_long_segments 会把
    chapter_idx 全写成父段下标（=0..n 递增），导致章节黑场（fadeblack 边界）
    与逐章情绪调色失效。这里用与章节卡排程同一时间源
    （_fallback_chapter_times 的 ## 标题字符比例）重新归属，边界与章卡一致。
    """
    if not chapter_times:
        return
    for seg in getattr(plan, "segments", []):
        ci = 0
        for k, ct in enumerate(chapter_times):
            if seg.start >= ct - 1e-6:
                ci = k
        setattr(seg, "chapter_idx", ci)

def _pure_video_items(plan, need_slack: float = 1.2) -> list:
    """纯视频模式 items：每段挑 1 个竖版实拍视频。

    选材策略（2026-09-09 重构）：
    - 素材池充足（≥段数×2）时整池按运动量轮转，每段不同素材 → 画面多样不重复；
    - 素材池不足时仍整池轮转（允许循环），仅保证不与上一段相邻同素材；
    - 不再要求 dur ≥ 段长（合成端 -stream_loop -1 本就循环铺满），短视频素材
      全部可入池，避免"只有 3-5 段够长素材时退化成 top-N 反复交替"（2026-09-09
      晚班实测：33 段新素材仅 3 段 ≥21s 够长，其余 30 段短素材全被旧过滤逻辑
      排除 → 成片只剩 3-4 个画面轮播，用户判定"不像真实视频"）。
    返回 [(视频路径, 段时长, 'video')]，零静态图。"""
    import scene_library
    base = scene_library.SCENES_DIR
    out = []
    picked_by_theme = {}  # theme -> 本轮已用素材集合（按主题隔离）
    prev_by_theme = {}    # theme -> 上一段用的素材（防相邻同素材）
    for seg in getattr(plan, "segments", []):
        seg_dur = max(2.0, float(seg.end - seg.start))
        vdir = base / seg.theme / "video"
        vids = sorted(vdir.glob("*.mp4")) if vdir.is_dir() else []
        if not vids:
            print(f"  ❌ 纯视频模式：主题 [{seg.theme}] 无 assets/scenes/<theme>/video/*.mp4")
            import sys
            sys.exit(1)
        # 全池按运动量降序（真实运动优先）；已运动量缓存，不重复 ffmpeg
        ranked = sorted(vids, key=_clip_motion, reverse=True)
        # 2026-09-10 修复：picked/prev 必须按主题隔离。原全局 picked 在 alt-theme
        # 多主题场景下，主池先耗尽时 clear() 会连带清空备主题已用记录 →
        # 备主题提前回绕复用（撒哈拉实测：desert 21 块仅用 11 段，每 11 块重复）。
        picked = picked_by_theme.setdefault(seg.theme, set())
        prev_pick = prev_by_theme.get(seg.theme)
        rest = [v for v in ranked if v not in picked and v != prev_pick]
        if not rest:
            # 整池轮转完一轮：打乱顺序再从头轮（2026-09-09：固定按运动量降序
            # 重放会让第 2 轮画面顺序与第 1 轮相同，观众感觉"后半段又把前半段
            # 播了一遍"——shuffle 后第 2 轮顺序不同，重复感消失）
            import random
            ranked = sorted(ranked, key=lambda v: random.random())
            rest = [v for v in ranked if v != prev_pick]
            picked.clear()
        pick = rest[0] if rest else ranked[0]
        picked.add(pick)
        prev_by_theme[seg.theme] = pick
        out.append((str(pick), seg_dur, "video"))
    return out

def _place_text_window(want: float, hold: float, busy: list, dur: float,
                       min_hold: float = 2.4, early_tol: float = 1.0) -> tuple:
    """在 busy（已排序的占用窗 [(s,e)]）的空闲缝里，为一条字卡找 [ts,te]。
    起点尽量贴近 want；窗口长度 ≤ hold 且 ≥ min_hold；找不到返回 None。

    2026-09-07 修复：禁止把字卡倒填进 want 之前的大空隙（曾导致金句卡
    倒序堆在开场：want≈362s 的卡被塞进 24-30s）。只接受起点 ≥ want-early_tol
    的缝隙；want 落在忙窗内时顺延到其后的缝；放不下则返回 None（宁可缺，
    不早出、不错位）。"""
    if not busy:
        start = max(0.3, want)
        if start < dur - 0.3:
            return start, min(dur - 0.3, start + hold)
        return None
    floor = max(0.0, want - early_tol)
    cursor = 0.0
    for a, b in busy:
        if a > cursor + min_hold + 0.2:
            gap_s, gap_e = cursor, a
            # 缝隙整体早于可用下限 → 不可倒填，跳过找后面的缝
            usable_s = max(gap_s + 0.3, floor)
            max_start = gap_e - 0.3 - min_hold
            if usable_s <= max_start:
                # 起点尽量贴近 want（缝内 clamp，且不早于 floor）
                start = min(max(want, usable_s), max_start)
                h = min(hold, gap_e - 0.3 - start)
                if h >= min_hold:
                    return start, start + h
        cursor = max(cursor, b)
    if cursor < dur - 1.0:
        start = max(cursor + 0.3, want)
        if start < dur - 1.0:
            h = min(hold, dur - start - 0.3)
            if h >= min_hold:
                return start, start + h
    return None


def _flt_join(*frags):
    """把若干滤镜片段拼成逗号分隔链：去除片段首尾逗号、丢弃空片段。

    2026-10-08 修：部分片段（p_fout / fade_out）自带前导逗号，
    若直接用 ",".join(...) 会产出 ",,"（空滤镜名）⇒ ffmpeg 报
    "Filter not found / No such filter: ''"。跨批裁剪时 p_fin/a_fin 又可能为空，
    因此统一走本函数归一化。（单张/非裁剪时输出与旧版逐字节一致）
    """
    out = []
    for f in frags:
        if not f:
            continue
        f = f.strip(",")
        if f:
            out.append(f)
    return ",".join(out)


def make_filter(plan, audio_dur: float, quotes: list[str],
                book_title: str, author: str = "", script_text: str = "",
                audio: str = "", items=None, pure_video=False,
                no_cta=False, t_off: float = 0.0, global_dur: float | None = None,
                chapter_times_abs=None, is_final_chunk: bool = True):
    """构建 ffmpeg filter_complex：Ken Burns + xfade + 金句文字
    plan: ScenePlan（支持可变时长分段 + 多场景）
    audio: 有 CHAP 时用于对齐章节/金句时间
    items: 外部构造好的素材列表（None=内部按静帧展平+视频替换）
    pure_video: 纯视频模式（2026-09-02 用户定案）——素材原样播放，
                零静态图/零 Ken Burns/零缩放增强，只做 cover 裁切+fps 对齐
    no_cta: 不叠结尾 CTA 引导帧（演示/预览用；章节卡有尾窗时防叠）
    返回 (flt, png_inputs, png_windows)：png_windows[i]=(start,end) 为该 PNG
    的显示窗口（None=全程常驻），供 main 用 -itsoffset 延迟输入缩短每层
    实际参与 overlay 的时长——2026-09-07 提速：17 层 PNG 原全部全程
    -loop 1 -t audio_dur 输入，实测每层全程 overlay ~0.13s/输出秒，
    10min 片仅文字层就吃掉 ~20min（22min 合成里的大头）；
    时窗层改短输入后几乎免费（窗口外无帧 → overlay 透传）。"""
    # ── 分块渲染支持（2026-09-26 OOM 根治·005）────────────────────────
    # t_off = 本批输出在整片时间轴上的起点（秒）；audio_dur = 本批时长；
    # global_dur = 整片总时长。默认 t_off=0/global_dur=None ⇒ 行为与旧版**完全一致**
    # （用于单批=整片的老路径）。分块时章节卡/金句卡按「绝对时间 → 本批本地时间」
    # 裁剪，进度条按 (t+t_off)/global_dur 走，书名片头只在本批（第 1 批）出现。
    _T0 = float(t_off or 0.0)
    _GDUR = float(global_dur) if global_dur else (_T0 + audio_dur)
    # 收集每层 PNG 显示窗口 [start,end]（None=全程）——key=层名，末尾按输入序对齐
    # 默认 (0,0)=层已生成但 filter 未引用（幽灵层如长片 CTA/首章卡），给极短输入即止
    win_by_name: dict = {}
    # 章节标题提取（## 标题）——先于素材循环，供情绪调色/章节卡/转场使用
    chapters = []
    for line in script_text.splitlines():
        line = line.strip()
        if line.startswith("##"):  # 只认 ## 章节标题（首行 # 书名不算章节）
            t = re.sub(r"^#+\s*", "", line).strip()
            if t:
                chapters.append(t)
    if items is None:
        items = plan.images_with_durations() if hasattr(plan, "images_with_durations") else \
            [(p, audio_dur / len(plan)) for p in plan]
        items = resolve_video_items(items)
    n = len(items)
    # item → 章节映射（段数=章节数时逐段对齐，否则兜底全部归第 0 章）
    seg_chapter, items_per_seg = [], []
    for si, seg in enumerate(getattr(plan, "segments", [])):
        cnt = 1 if pure_video else len(getattr(seg, "images", []) or [])
        ch_idx = getattr(seg, "chapter_idx", si)  # 子段化后归原章（2026-09-02）
        items_per_seg.append(cnt)
        seg_chapter += [ch_idx] * cnt
    if len(seg_chapter) != n:
        seg_chapter = [0] * n
    if pure_video:
        # 纯视频每段 1 段素材=整章，段落级就近取值无意义 → 用章节级多数投票
        n_groups = max(seg_chapter) + 1 if seg_chapter else 0
        ch_filters = _group_emotion_filters(
            script_text, chapters, list(getattr(plan, "segments", [])), n_groups)
        item_emotions = [
            ch_filters[seg_chapter[i]] if seg_chapter
            and seg_chapter[i] < len(ch_filters) else ""
            for i in range(n)]
    else:
        item_emotions = _item_emotion_filters(script_text, chapters, seg_chapter,
                                              items_per_seg)
    # 交叉溶解时长动态化（2026-08-30 修复短版冻结 bug）：
    # 固定 1.5s 在短版（每图 1.3-1.6s）会导致 offset=total-XFADE 为负 → xfade 冻结。
    # 取 min(1.5, 最短图时长*0.5)，保证 offset 恒为正；长版（每图 10s+）不受影响。
    min_dur = min(d for _, d, _ in items) if items else audio_dur
    xfade_dur = min(XFADE_DUR, max(0.4, min_dur * 0.5))
    parts = []
    # 每张图 Ken Burns 缩放（独立时长）；非 1080×1920 先归一化，再降采样给 zoompan
    # 缩放速度按段时长分配：zoom 从 1.0→1.15 铺满整段（on=输出帧号），避免"4秒后静止"
    # 输入用单帧（不用 -loop 1 循环流），d 扩到 dur+xfade_dur 保证 xfade 重叠区帧数，
    # 避免循环流输入被 zoompan 逐帧放大（N 输入帧 × d 输出帧 = 数百倍冗余计算）
    for i, item in enumerate(items):
        img, dur, kind = item
        zoom_in = (i % 2 == 0)
        emo = item_emotions[i] if i < len(item_emotions) else ""
        emo_sfx = f",{emo}" if emo else ""
        if kind == "video":
            if pure_video:
                # 纯视频模式（用户定案 2026-09-02）：素材原样播放，
                # 只做 cover 裁切 + fps 对齐，零 zoompan/零缩放增强/零起点偏移
                parts.append(
                    f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                    f"crop={W}:{H},fps={FPS},"
                    f"scale={W}:{H}:flags=lanczos{emo_sfx},"
                    f"trim=duration={dur+xfade_dur},setpts=PTS-STARTPTS[v{i}]"
                )
                continue
            # 旧视频分支（非纯视频模式保留）：cover 裁切 + 轻微 zoom(1.0→1.05)
            # + 段起点偏移（第 i 段从素材 i*3s 起播，配合 -stream_loop -1 循环取帧）
            start = i * 3
            parts.append(
                f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},fps={FPS},scale={ZOOM_W}:{ZOOM_H},"
                f"zoompan=z='min(1.0+0.05*on/{max(int(dur*FPS),1)},1.05)':"
                f"d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"s={ZOOM_W}x{ZOOM_H}:fps={FPS},"
                f"scale={W}:{H}:flags=lanczos{emo_sfx},"
                f"trim=start={start}:duration={dur+xfade_dur},setpts=PTS-STARTPTS[v{i}]"
            )
        else:
            zexpr = (f"min(1.0+0.15*on/{max(int(dur*FPS),1)},1.15)"
                     if zoom_in else
                     f"max(1.15-0.15*on/{max(int(dur*FPS),1)},1.0)")
            normalize = ("" if _image_is_1080x1920(str(img)) else
                         f"scale={W}:{H}:force_original_aspect_ratio=increase,"
                         f"crop={W}:{H},")
            parts.append(
                f"[{i}:v]{normalize}scale={ZOOM_W}:{ZOOM_H},"
                f"zoompan=z='{zexpr}':"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={int((dur+xfade_dur)*FPS)}:s={ZOOM_W}x{ZOOM_H}:fps={FPS},"
                f"scale={W}:{H}:flags=lanczos{emo_sfx},"
                f"trim=duration={dur+xfade_dur},setpts=PTS-STARTPTS[v{i}]"
            )
    # xfade 交叉溶解（累计可变时长）
    # 2026-08-30 修复：total 必须 += dur（不能 -= xfade）。
    # xfade 输出时长 = offset + B总长，而 offset = total - xfade 已含过渡扣除，
    # 再减 xfade 会导致累计缩水（长版每图15s缩10%不明显；短版每图1.35s错位一半，
    # 实测 40 图总长 30.4s vs 音频 56.8s，starry 段整体前移 10s）。
    prev = "v0"
    total = items[0][1]
    pool_i = 0
    for i in range(1, n):
        out = f"x{i}"
        # 章节交界 → fadeblack 1s 黑场；段内 → 转场池轮换（2026-09-02）
        is_chapter_boundary = seg_chapter[i] != seg_chapter[i - 1]
        if is_chapter_boundary:
            trans = "fadeblack"
            td = min(CHAPTER_XFADE_DUR, max(0.4, min_dur * 0.5))
        else:
            trans = XFADE_POOL[pool_i % len(XFADE_POOL)]
            pool_i += 1
            td = xfade_dur
        offset = total - td
        parts.append(f"[{prev}][v{i}]xfade=transition={trans}:duration={td}:offset={offset}[{out}]")
        prev = out
        total += items[i][1]

    # ── 文字层（PIL 预渲染 PNG overlay，替代 drawtext）──
    import text_layers as tl
    audio_chapter_starts = read_audio_chapters(audio)
    layers = tl.render_all(book_title, quotes, chapters, author=author,
                           watermark=book_title)
    # 章节卡（序号+标题+背景虚化）：替换旧的小章节标签，背景=章节首帧场景
    if chapters:
        cards = tl.render_chapter_cards(chapters, _chapter_bg_images(plan, len(chapters)))
        layers.update(cards)
        for ci in range(len(chapters)):
            layers.pop(f"chapter_{ci}", None)  # 旧小标签弃用，避免死输入
    # 全部文字层作为 PNG 输入
    png_inputs = []
    png_map = {}
    for k, v in layers.items():
        if k == "_tmpdir":
            continue
        png_inputs.append(v)
        png_map[k] = len(png_inputs) - 1
    n_png = len(png_inputs)
    png_base = n  # PNG 输入基础偏移 = 图片输入数
    text_parts = []
    prev_v = prev
    # ── 文字时间窗排程（2026-09-02 用户打回修复：任何时刻最多一组字卡）──
    # 章节卡窗口优先固定；书名卡淡出提前避让首卡；金句只放进空闲缝隙。
    busy = []  # [(start, end)] 已占用的字卡可见窗
    # ② 章节卡窗口（先算，供书名/金句避让）
    card_wins = []
    if chapters:
        # 段数=章节数（标记驱动）时直接用 plan 段起点——与 xfade 黑场边界严格对齐
        plan_segs = getattr(plan, "segments", [])
        if chapter_times_abs:
            # 分块渲染：整片绝对章节起点由调用方传入（子计划段数≠章节数，本地推算无意义）
            chapter_times = [float(x) for x in chapter_times_abs]
        elif len(plan_segs) == len(chapters):
            chapter_times = [seg.start for seg in plan_segs]
        else:
            # 段数≠章节数（TTS 子段化/长片）时禁止拿音频 CHAP 起点当章节起点：
            # MP3 CHAP 是 TTS 分段标记（Part N，数量≈TTS 表演块），与讲书稿
            # 「## 章节」无关，硬取会把章节卡全压到开场（2026-09-07 芒果街
            # 验收打回）。一律按 ## 标题在稿中的字符位置比例映射到音频时间轴。
            chapter_times = _fallback_chapter_times(
                chapters, script_text, audio_dur)
        for ci, ch in enumerate(chapters):
            if ci == 0:
                continue
            ck = f"card_{ci}"
            if ck not in png_map:
                continue
            st = chapter_times[ci] - _T0      # 本批渲染内的本地时间（分块安全）
            if st < -0.05 or st > audio_dur - 1.2:
                continue                      # 该章节卡不在本批时间窗内 → 跳过
            et_limit = audio_dur - 0.5
            if "cta" in png_map and audio_dur <= 90 and not no_cta:
                et_limit = min(et_limit, audio_dur - 4.0 - 0.3)  # CTA 前收
            if ci < len(chapters) - 1:
                et = min(st + 3.2, chapter_times[ci + 1] - _T0 - 0.5, et_limit)
            else:
                et = min(st + 3.2, et_limit)
            if et - st < 1.2:
                continue
            card_wins.append((ci, st + 0.2, et))  # (章节下标, 淡入点, 淡出完成点)
    # ① 书名：0s 全显；淡出起点提前避让首张章节卡（短片章节早时不再叠卡）
    bk_fade_out = 8.5
    if card_wins:
        # 首卡淡入前需留 ≥0.8s 淡出 + 0.2s 缓冲
        bk_fade_out = min(bk_fade_out, card_wins[0][1] - 0.3 - 0.8 - 0.2)
    bk_fade_out = max(0.6, bk_fade_out)
    bk_idx = png_map["book"]
    if _T0 > 0.05:
        # 分块渲染：书名片头只属于第 1 批（本地 0s）；其余批次置幽灵层（输入 0.5s 即止）
        win_by_name["book"] = (0.0, 0.0)
    else:
        win_by_name["book"] = (0.0, min(audio_dur, bk_fade_out + 0.8 + 0.2))
        text_parts.append(f"[{png_base+bk_idx}:v]format=rgba,"
                          f"fade=t=in:st=0:d=0.3:alpha=1,"
                          f"fade=t=out:st={bk_fade_out:.2f}:d=0.8:alpha=1[bk]")
        text_parts.append(f"[{prev_v}][bk]overlay=0:0[o_book]")
        prev_v = "o_book"
        busy.append((0.0, bk_fade_out + 0.8))
    # 生成章节卡 overlay（窗口已先占位）
    for ci, cin, cout in card_wins:
        c_idx = png_map[f"card_{ci}"]
        win_by_name[f"card_{ci}"] = (max(0.0, cin - 0.2), min(audio_dur, cout + 0.2))
        text_parts.append(f"[{png_base+c_idx}:v]format=rgba,"
                          f"fade=t=in:st={cin}:d=0.4:alpha=1,"
                          f"fade=t=out:st={cout-0.5}:d=0.5:alpha=1[card{ci}]")
        text_parts.append(f"[{prev_v}][card{ci}]overlay=0:0[o_card{ci}]")
        prev_v = f"o_card{ci}"
        busy.append((cin, cout))
    # CTA 帧窗也占位（防金句与结尾引导叠字）
    if "cta" in png_map and audio_dur <= 90 and not no_cta:
        busy.append((max(0.0, audio_dur - 4.0), audio_dur))
    busy.sort()

    # ③ 金句：按稿中位置映射 CHAP 时间轴，但只放进 busy 的空闲缝隙
    # （不能取前N个CHAP——数量不一致会全堆开头；2026-09-02 增加缝隙排程防叠字）
    if quotes:
        fallback_quote_times = _fallback_quote_times(quotes, _GDUR)
        # 分块渲染：金句时间轴一律按**整片**时长(_GDUR)计算 ⇒ 得到整片绝对时间，
        # 再由 _qloc = 绝对时间 − _T0 落到本批本地时间（_GDUR==audio_dur 时为旧行为）
        quote_times = _quote_times(quotes, script_text,
                                   audio_chapter_starts, _GDUR)
        # 2026-10-07（005 根治 ·《清欢》#5 漏渲的真根因）：此处 audio_dur 在分块渲染时是
        # **本批时长**（如 87.0s / 56.5s），≤90 ⇒ has_cta 被误判为 True，导致末句预留、
        # 「保持到结尾」等 end-of-film 逻辑**在所有分块里全部失效**（整片时长 577.5 的判定才正确）。
        # 改按整片时长 _GDUR 判定：单批时 _GDUR==audio_dur，行为与旧版一致。
        has_cta = "cta" in png_map and _GDUR <= 90
        # 2026-09-19（005 补丁回移）：末句升华金句先占片尾窗，否则被前序金句抢走尾巴后丢弃
        # （《一个人的好天气》v1 就是末句「一个人，也会遇上好天气。」整张卡没渲染出来）
        _RESERVED = [None]
        # 2026-10-07（005 根治 ·《清欢》末句金句卡**整卡漏渲**）：
        # 旧式用 audio_dur（=本批时长）算末句预留窗 ⇒ 分块时算不出整片绝对时间；而预留窗一旦
        # 横跨批次边界（《清欢》519.24→531.24 跨 520.9s），非末批 is_final_chunk=False 直接
        # 放弃预留（交缝隙排程→被 busy 挤掉），末批又因 _qloc<0 把整卡 continue ⇒ 两侧都不画、
        # 静默丢卡（无报错）。修法：末句窗一律按**整片绝对时间**（_GDUR）算，再裁剪到本批本地
        # 窗口；跨批时两侧各画自己那一段（裁剪侧**不淡入/不淡出**，接缝处保持满 alpha ⇒ 无缝）。
        # 单批（_T0=0、_GDUR==audio_dur）时与原式逐字等价。
        if quotes and not has_cta:
            _qi = len(quotes) - 1
            _w = _clip_display_start(quote_times[_qi], _GDUR)
            if _GDUR - _w <= 9.0:
                _w = max(0.0, _GDUR - 9.0)
            # 2026-09-21 修复（《朱元璋传》130.2s 事故根因）：
            # 原式 `_w + max(2.4, audio_dur-_w-0.3)` 在末句远离片尾时会把占位窗一路撑到片尾
            # （453.91 → 584.12s，盖住整个尾声并与尾声章节卡叠字）。
            # 改为与下方 hold 逻辑同口径：仅当末句天然贴近片尾（≤18s）才允许「保持到结尾」，
            # 否则占位窗 = 标准时长（长版 12s / 短版 6s）。
            _hold_max = max(2.4, _GDUR - _w - 0.3) if _GDUR - _w <= 18 else (6.0 if _GDUR <= 90 else 12.0)
            _e = min(_GDUR - 0.3, _w + _hold_max)
            _ls = max(0.0, _w - _T0)                 # 裁剪到本批本地时间
            _le = min(audio_dur, _e - _T0)
            _clip_head = bool(_w < _T0 - 0.01)       # 窗首在本批之前 ⇒ 本批只画尾段
            _clip_tail = bool(_e > _T0 + audio_dur + 0.01)   # 窗尾在本批之后 ⇒ 本批只画头段
            if _le - _ls >= 0.5:
                # 占位窗与已排章节卡做碰撞消解：重叠则放弃占位，交回 _place_text_window 找缝隙（防叠字）
                _free = all(_le <= s + 1e-6 or _ls >= t - 1e-6 for (s, t) in busy)
                if _free:
                    _RESERVED[0] = (_ls, _le, _clip_head, _clip_tail)
                    busy.append((_ls, _le))
                    busy.sort()
                    _tag = "跨批裁剪" if (_clip_head or _clip_tail) else "整段"
                    print(f"  🧷 末句金句片尾预留 {_w:.2f} → {_e:.2f}s（整片）｜本批 "
                          f"{_ls:.2f}→{_le:.2f}s（{_tag}）")
                else:
                    print(f"  ⚠️ 末句金句占位窗（本批 {_ls:.2f}→{_le:.2f}s）与章节卡重叠 → 放弃占位，改由缝隙排程处理")
        for qi, q in enumerate(quotes):
            qk = f"quote_{qi}"
            _is_lastq = (qi == len(quotes) - 1)
            _qloc = (quote_times[qi] if qi < len(quote_times) else 0.0) - _T0
            # 末句即便起点落在本批之前，只要预留窗与本批相交就要画（2026-10-07 跨批裁剪修复）
            if not (_is_lastq and _RESERVED[0] is not None) and (_qloc < -0.3 or _qloc > audio_dur + 0.3):
                # 2026-10-08 诊断（《一个人的朝圣》q3 整卡漏渲）：非末句的跨批窗不会被裁剪
                # ⇒ 若上一批也排不下（窗口紧贴批尾）就整卡消失。此处显式告警，便于交付前发现。
                if _qloc < -0.3 and _qloc + (6.0 if _GDUR <= 90 else 12.0) > 0.5:
                    print(f"  ⚠️ 金句卡{qi} 名义起点 {_qloc:+.2f}s（批前）且窗跨本批但未裁剪 "
                          f"→ 本批不画；请检查上一批是否已画（否则整卡漏渲）")
                continue                      # 分块渲染：该金句不在本批时间窗内
            is_last = _is_lastq and is_final_chunk
            # 短版（≤90s）金句显示 6s（3-4 句字卡不重叠）；长版 12s
            # 2026-10-08 修（与 2026-10-07 的 has_cta 同类）：分块渲染时 audio_dur 是**本批
            # 时长**（如 83.5s ≤ 90）⇒ 长片的金句卡被误按短版只显示 6s（同一部片内批间还不一致）。
            # 改按整片时长 _GDUR 判定：单批时 _GDUR==audio_dur，行为与旧版一致。
            quote_hold = 6.0 if _GDUR <= 90 else 12.0
            want = _clip_display_start(_qloc, audio_dur)
            # 末句升华金句：线性映射按全长(含片尾 AI 声明 ~6.8s)会把稿末
            # 内容整体后移最多 ~7s，若落在最后 9s 内则拉回声明起点前，
            # 让字卡盖住旁白尾句并保持到结尾（2026-09-07 芒果街修复）
            if is_last and audio_dur - want <= 9.0 and not has_cta:
                want = max(0.0, audio_dur - 9.0)
            # 末句若天然靠近片尾（无 CTA）则意图保持到结尾（升华收束）
            if is_last and audio_dur - want <= 18 and not has_cta:
                hold = max(2.4, audio_dur - want - 0.3)
            else:
                hold = quote_hold
            _clip_head = _clip_tail = False
            if _RESERVED[0] is not None and _is_lastq:
                placed = _RESERVED[0][:2]    # 末句已预留（可能已按批裁剪），直接落地
                _clip_head, _clip_tail = _RESERVED[0][2], _RESERVED[0][3]
            else:
                placed = _place_text_window(want, hold, busy, audio_dur)
            if placed is None:
                # 2026-09-19 第二机会：放宽允许提前量再试一次（仍不会叠字，只是卡比旁白略早）
                _rt = float(__import__("os").environ.get("QY_EARLY_TOL", "3.0"))
                placed = _place_text_window(want, hold, busy, audio_dur, early_tol=_rt)
                if placed is not None:
                    print(f"  🩹 金句卡{qi} 走第二机会（提前量放宽至 {_rt}s）→ {placed[0]:.2f}s")
            if placed is None:
                continue  # 仍无缝隙 → 该句不显示（宁可缺不叠字，但必须在交付说明里报实际张数）
            ts, te = placed
            # 跨批尾部裁剪（窗在本批之后还有）：不淡出，接缝处保持满 alpha（防批间闪一下）
            if _clip_tail or (is_last and te >= audio_dur - 0.2 and not has_cta):
                fade_out = ""      # 跨批接缝 / 保持到结尾：都不淡出
            else:
                fade_out = f",fade=t=out:st={te-0.8:.2f}:d=0.8:alpha=1"
            # 跨批头部裁剪（窗在本批之前已开始）：不淡入，本批首帧即满 alpha
            fade_in_expr = "" if _clip_head else None
            # 2026-09-21（根治 · 005）：超长金句已由 text_layers 拆成
            # quote_i / quote_i_b / quote_i_c … 多张（不再静默丢字）。
            # 这里把**已排好的同一窗口均分**给各张卡、顺序播放；
            # 单张时（n_parts == 1）生成的 filter 字符串与旧版**逐字节一致**。
            part_names = [qk] + [f"{qk}_{c}" for c in "bcdefghij" if f"{qk}_{c}" in png_map]
            n_parts = len(part_names)
            _span = te - ts
            for pi, pname in enumerate(part_names):
                p_ts = ts + _span * pi / n_parts
                p_te = ts + _span * (pi + 1) / n_parts
                if pi < n_parts - 1:
                    p_fout = (f",fade=t=out:st={max(p_ts + 0.5, p_te - 0.8):.2f}:d=0.8:alpha=1")
                else:
                    p_fout = fade_out
                p_idx = png_map[pname]
                if n_parts == 1:
                    lbl, out_lbl = f"q{qi}", f"p{qi}"
                else:
                    lbl, out_lbl = f"q{qi}_{pi}", f"p{qi}_{pi}"
                win_by_name[pname] = (max(0.0, p_ts - 0.2), min(audio_dur, p_te + 0.2))
                if fade_in_expr == "" and pi == 0:
                    p_fin = ""           # 跨批头部裁剪：本批首帧即满 alpha
                else:
                    p_fin = f"fade=t=in:st={p_ts+0.5:.2f}:d=0.8:alpha=1"
                # 2026-10-08 修：跨批时 p_fin 可能为空、p_fout 自带前导逗号
                # ⇒ 用 _flt_join 归一化（否则产出 ",," ⇒ ffmpeg Filter not found）
                _p_chain = _flt_join("format=rgba", p_fin, p_fout)
                text_parts.append(f"[{png_base+p_idx}:v]{_p_chain}[{lbl}]")
                text_parts.append(f"[{prev_v}][{lbl}]overlay=0:0[{out_lbl}]")
                prev_v = out_lbl
            # 出处：仅最后一句（与金句同窗，属同一组文字）
            if (is_last or _clip_head or _clip_tail) and "attribution" in png_map:
                a_idx = png_map["attribution"]
                win_by_name["attribution"] = (max(0.0, ts - 0.2), min(audio_dur, te + 0.2))
                a_fin = "" if fade_in_expr == "" else f"fade=t=in:st={ts+0.5:.2f}:d=0.8:alpha=1"
                _a_chain = _flt_join("format=rgba", a_fin, fade_out)
                text_parts.append(f"[{png_base+a_idx}:v]{_a_chain}[attr]")
                text_parts.append(f"[{prev_v}][attr]overlay=0:0[p_attr]")
                prev_v = "p_attr"
            busy.append((ts, te))
            busy.sort()

    # ④⑤ 进度条：轨道常驻 + 填充 crop 增长
    # 2026-09-07 提速②：常驻层先 crop 内容 bbox 再定位 overlay——混合面积
    # 从全屏 1080×1920 降到内容区（track 781×7/wm 112×28/badge 182×47），
    # 4 常驻层实测 66.7s→33.6s（120s 样本）。fill 只裁高度(1080×15)保留
    # 动态宽度 crop（iw=1080 不变，进度表达式语义不变），overlay 落到 y=1523。
    pt_idx = png_map["progress_track"]
    text_parts.append(f"[{png_base+pt_idx}:v]format=rgba,"
                      f"crop=781:7:120:1530,"
                      f"pad=781:7:0:0:black@0[pt]")
    text_parts.append(f"[{prev_v}][pt]overlay=120:1530[t_pt]")
    prev_v = "t_pt"
    pf_idx = png_map["progress_fill"]
    _prog = (f"min((t+{_T0:.3f})/{_GDUR:.3f}\\,1)" if _T0 > 0.001
             else f"min(t/{audio_dur}\\,1)")
    text_parts.append(f"[{png_base+pf_idx}:v]format=rgba,"
                      f"crop=1080:15:0:1523,"
                      f"crop=w=max(2\\,iw*{_prog}):h=15[pf]")
    text_parts.append(f"[{prev_v}][pf]overlay=0:1523[t_pf]")
    prev_v = "t_pf"

    # ⑥ 水印（crop 区域动态取 PNG 实际内容 bbox——文字长度可变，写死会截断）
    if "watermark" in png_map:
        w_idx = png_map["watermark"]
        wm_path = png_inputs[w_idx]
        wx, wy, wx2, wy2 = 0, 0, 1, 1
        if HAS_PIL:
            try:
                with Image.open(wm_path) as _im:
                    _bb = _im.getbbox()
                if _bb:
                    wx, wy, wx2, wy2 = _bb
            except Exception:
                pass
        text_parts.append(f"[{png_base+w_idx}:v]format=rgba,"
                          f"crop={wx2-wx}:{wy2-wy}:{wx}:{wy}[wm]")
        text_parts.append(f"[{prev_v}][wm]overlay={wx}:{wy}[wm_out]")
        prev_v = "wm_out"

    # ⑦.5 结尾 CTA 引导帧（2026-08-30：片尾最后 4s 淡入，蔡格尼克+互动）
    # 只对短版（≤90s）启用——长版正片末尾是金句升华，不叠加引导
    if "cta" in png_map and audio_dur <= 90 and not no_cta:
        c_idx = png_map["cta"]
        c_st = max(0.0, audio_dur - 4.0)
        win_by_name["cta"] = (c_st, audio_dur)
        text_parts.append(f"[{png_base+c_idx}:v]format=rgba,"
                          f"fade=t=in:st={c_st}:d=0.5:alpha=1[cta]")
        text_parts.append(f"[{prev_v}][cta]overlay=0:0[cta_out]")
        prev_v = "cta_out"

    # ⑧ AI 生成角标（合规标识，常驻最上层）——crop 内容区(182×47@839,1800)再定位
    if "ai_badge" in png_map:
        a_idx = png_map["ai_badge"]
        text_parts.append(f"[{png_base+a_idx}:v]format=rgba,"
                          f"crop=182:47:839:1800[ab]")
        text_parts.append(f"[{prev_v}][ab]overlay=839:1800,format=yuv420p[vout]")
    else:
        text_parts.append(f"[{prev_v}]format=yuv420p[vout]")

    parts.extend(text_parts)
    # 按 png_inputs 顺序输出窗口（reverse png_map: idx→name）
    # 常驻层（全程参与 overlay）显式 None；已记录窗口的层用窗口；其余幽灵层 (0,0)
    PERMANENT = {"progress_track", "progress_fill", "watermark", "ai_badge"}
    idx_to_name = {v: k for k, v in png_map.items()}
    png_windows = []
    for i in range(len(png_inputs)):
        name = idx_to_name[i]
        if name in PERMANENT:
            png_windows.append(None)
        else:
            png_windows.append(win_by_name.get(name, (0.0, 0.0)))
    return ";".join(parts), png_inputs, png_windows


def get_duration(audio: str) -> float:
    """获取音频时长"""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", audio], capture_output=True, text=True, timeout=30)
    return float(r.stdout.strip() or 60)


def main():
    ap = argparse.ArgumentParser(description="bookmadebook 视频合成器")
    ap.add_argument("--script", required=True, help="讲书稿 txt")
    ap.add_argument("--audio", required=True, help="音频 mp3")
    ap.add_argument("--output", default="output.mp4", help="输出视频路径")
    ap.add_argument("--theme", default="auto", choices=["auto"] + sorted(set(
        list(THEMES.keys()) + ["palace", "sunrise", "starry", "rain", "library",
                               "warm_home", "snow", "tech_city", "temple",
                               "arctic", "ww2", "ship", "hongkong", "pasture",
                               "finance", "guyuan"])),
                    help="实景主题；auto=按内容自动选择（默认）；手动指定则整片使用该主题")
    ap.add_argument("--scene-from", default="auto", choices=["auto", "script", "manual"],
                    help="场景来源：auto=标记+自动检测，script=仅用标记，manual=仅用--theme")
    ap.add_argument("--alt-theme", default="none",
                    help="开篇交替的备用主题（如 desert）；none=不交替（默认）")
    ap.add_argument("--alt-window", type=float, default=60.0,
                    help="开篇双主题交替窗口秒数（默认 60s，按 4 块主/备交替）")
    ap.add_argument("--dry-run", action="store_true", help="只输出场景规划不合成")
    ap.add_argument("--book", default="", help="书名（封面文字）")
    ap.add_argument("--author", default="", help="作者")
    ap.add_argument("--fast", action="store_true", help="快速模式：crf 26（默认 preset faster；长视频/预览用）")
    ap.add_argument("--sfx", default="none", choices=["none", "tick"],
                    help="音效锚点（2026-08-30）：none=纯人声（默认）；tick=开场+每20s 低频柔和钟声（-36dB，听觉锚点不喧宾夺主）")
    ap.add_argument("--pure-video", action="store_true",
                    help="[兼容保留] 纯视频模式已为默认（2026-09-02 用户定案），显式传此参数无额外效果")
    ap.add_argument("--legacy-stills", action="store_true",
                    help="显式退回旧静态图 Ken Burns 路径（默认已纯视频：实拍视频原样播放，零静态图/零缩放）")
    ap.add_argument("--no-cta", action="store_true",
                    help="不叠结尾 CTA 引导帧（演示/预览；短片尾章卡有窗时防叠字）")
    args = ap.parse_args()
    if args.legacy_stills and args.pure_video:
        ap.error("--pure-video 与 --legacy-stills 互斥（纯视频已是默认，无需传 --pure-video）")
    pure_video = not args.legacy_stills  # 纯视频默认（2026-09-02 用户定案，cron 无需额外传参）

    def _abs(p: str) -> str:
        pth = Path(p)
        return str(pth if pth.is_absolute() else Path(_ORIG_CWD) / pth)

    args.script = _abs(args.script)
    args.audio = _abs(args.audio)
    args.output = _abs(args.output)

    script_text = Path(args.book).read_text(encoding="utf-8") if False else \
        Path(args.script).read_text(encoding="utf-8", errors="replace")
    book_title = args.book or Path(args.script).stem
    quotes = extract_quotes(script_text)

    print(f"📖 书名: {book_title}")
    print(f"💬 提取金句: {len(quotes)} 句")
    for q in quotes:
        print(f"   「{q}」")

    audio_dur = get_duration(args.audio)
    print(f"⏱️ 音频时长: {audio_dur:.1f}s")

    # 场景规划（scene_selector：手动 > 标记 > 自动检测）
    import scene_selector
    theme_arg = args.theme
    if args.scene_from == "manual":
        theme_arg = args.theme if args.theme != "auto" else "desert"
    plan = scene_selector.select_scenes(script_text, theme_arg, audio_dur, args.audio)
    if args.alt_theme and args.alt_theme != "none":
        import scene_library as _sl
        _alt_id = scene_selector.normalize_theme(args.alt_theme) or args.alt_theme
        _alt_dir = _sl.SCENES_DIR / _alt_id / "video"
        _alt_pool = sorted(_alt_dir.glob("*.mp4")) if _alt_dir.is_dir() else []
        if len(_alt_pool) < ALT_POOL_MIN:
            # 备主题出现间隔 = 块长 × ALT_TAIL_CHUNKS（默认 7.5s×4 = 30s）→ 重复周期 = 池段数 × 该间隔
            _slot = max(6.0, (max(8.0, args.alt_window) / 2.0) / ALT_TAIL_CHUNKS) * ALT_TAIL_CHUNKS
            print(f"⚠️ 备主题池偏小：{_alt_id} 仅 {len(_alt_pool)} 段（建议 ≥{ALT_POOL_MIN}）"
                  f"→ 备主题每 {_slot:.0f}s 出现一次，预计重复周期 ≈ {len(_alt_pool) * _slot:.0f}s，"
                  f"成片会出现可见的画面重复（调度实测 4 段池 = 120s 周期）。"
                  f"建议先扩库，或改用 --alt-theme none（整片单主题）")
        _main_theme = scene_selector.normalize_theme(args.theme) or theme_arg
        _chs = [re.sub(r"^#+\s*", "", ln).strip()
                for ln in script_text.splitlines() if ln.strip().startswith("##")]
        _chs = [c for c in _chs if c]
        _ct = _fallback_chapter_times(_chs, script_text, audio_dur) if _chs else []
        plan = _apply_alt_theme(plan, _main_theme,
                                scene_selector.normalize_theme(args.alt_theme) or args.alt_theme,
                                window=args.alt_window, chapter_times=_ct)
        print(f"🔀 开篇双主题交替：{_main_theme} ↔ {args.alt_theme}（前 {args.alt_window:.0f}s 4 块交替）")
    if pure_video and audio_dur > 90:
        # 长片（10 分钟正文）长段子段化（~30s/子段），防"一章 100s 只循环同一段素材"；
        # 短片≤90s 本就多段轮换且需保持章卡-黑场严格对齐，不拆
        plan = _split_long_segments(plan, audio_dur)
    _ct = []
    if args.alt_theme and args.alt_theme != "none":
        _chs = [re.sub(r"^#+\s*", "", ln).strip()
                for ln in script_text.splitlines() if ln.strip().startswith("##")]
        _chs = [c for c in _chs if c]
        _ct = _fallback_chapter_times(_chs, script_text, audio_dur) if _chs else []
        _assign_chapter_idx_by_time(plan, _ct)
    print(f"🎬 场景规划: {len(plan.segments)} 段" + ("（纯视频子段化）" if pure_video else ""))
    for seg in plan.segments:
        print(f"   [{seg.start:.0f}s-{seg.end:.0f}s] {seg.theme}"
              + (f" {seg.chapter_title}" if seg.chapter_title else ""))

    if args.dry_run:
        print("✅ dry-run 完成（未合成）")
        return

    with tempfile.TemporaryDirectory(prefix="lb_video_") as td:
        tmpdir = Path(td)
        print("🖼️ 加载本地素材库...")
        import scene_library
        plan = scene_library.load_plan_images(plan)
        if pure_video:
            # 纯视频模式：每段 1 个实拍视频（images 仍加载，仅作章节卡背景虚化用）
            items = _pure_video_items(plan)
            print(f"🎬 纯视频模式：每段 1 段实拍视频（{len(items)} 段，零静态图）")
        else:
            # 短片/演示限帧（2026-09-02）：BOOKMADEBOOK_IMAGES_PER_SEG=N 时每段最多用 N 张静帧，
            # 拉长单帧停留（默认不启用，10 分钟长片/60s 钩子节奏不受影响）
            _cap = os.environ.get("BOOKMADEBOOK_IMAGES_PER_SEG")
            if _cap:
                _n = max(1, int(_cap))
                for _seg in plan.segments:
                    _seg.images = _seg.images[:_n]
            items = resolve_video_items(plan.images_with_durations())
        images = [p for p, _, _ in items]
        durations = [d for _, d, _ in items]
        n_vid = sum(1 for _, _, k in items if k == "video")
        print(f"✅ 使用 {len(images)} 段素材（实拍视频 {n_vid} 段 + 静态图 {len(images)-n_vid} 段）")

        # 视频帧流（无音频）
        flt, png_inputs, png_windows = make_filter(plan, audio_dur, quotes, book_title,
                                      args.author, script_text, args.audio,
                                      items=items, pure_video=pure_video,
                                      no_cta=args.no_cta)
        video_mp4 = tmpdir / "video_noaudio.mp4"
        cmd = ["ffmpeg", "-y", "-v", "error"]
        # 图片输入用单帧（Ken Burns 由 zoompan 的 d 参数生成帧序列），
        # 不用 -loop 1 循环流——循环流会让 zoompan 对每个输入帧都输出 d 帧，
        # 产生 N×d 倍冗余中间帧（实测 175 输入帧 × d=175 = 30,625 帧）
        for path, _dur, kind in items:
            if kind == "video":
                # 短视频循环铺满段长（trim 截断）；图片保持单帧输入
                cmd += ["-stream_loop", "-1", "-i", str(path)]
            else:
                cmd += ["-i", str(path)]
        # 文字层 PNG 输入（2026-09-07 提速：时窗层按显示窗口延迟+限时输入，
        # 窗口外无帧 → overlay 透传零成本；仅常驻层全程输入）
        for png, win in zip(png_inputs, png_windows):
            if win is None:
                cmd += ["-loop", "1", "-t", str(audio_dur), "-i", str(png)]
            else:
                st, et = win
                dur = max(0.5, et - st)
                cmd += ["-itsoffset", f"{st:.3f}", "-loop", "1",
                        "-t", f"{dur:.3f}", "-i", str(png)]
        cmd += ["-filter_complex", flt, "-map", "[vout]",
                "-c:v", "libx264", "-preset", "faster",
                "-crf", "26" if args.fast else "23",
                "-t", f"{audio_dur}", str(video_mp4)]
        if pure_video:
            print("🎬 合成视频（实拍视频原样播放 + 黑场转场 + 章节卡/金句字卡）...")
        else:
            print("🎬 合成视频（Ken Burns + 交叉溶解 + 金句）...")
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
        if r.returncode != 0:
            print(f"❌ 合成失败: {r.stderr[-500:]}")
            sys.exit(1)

        # 混入音频
        print("🎵 混入音频...")
        # -map_metadata -1：丢弃源 mp3 的 ID3 CHAP 章节，否则章节会被
        # mux 成 text 轨带进 mp4（时长可能超出正片，播放器判定文件异常）
        # -movflags +faststart：moov 移到文件头，提升流式播放兼容性
        cmd2 = ["ffmpeg", "-y", "-v", "error", "-i", str(video_mp4),
                "-i", args.audio, "-map", "0:v:0", "-map", "1:a:0",
                "-map_metadata", "-1", "-c:v", "copy", "-c:a", "aac",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-b:a", "128k", "-movflags", "+faststart",
                "-shortest", args.output]
        # 音效锚点（2026-08-30 可选，--sfx tick：开场+每20s 一个低频柔和钟声）
        # 默认 none=纯人声红线；音量 -36dB 以下，仅作听觉锚点不喧宾夺主
        if getattr(args, "sfx", "none") == "tick":
            n_tick = max(1, int(audio_dur / 20))
            sfx_parts, sfx_mix = [], []
            for k in range(n_tick):
                delay_ms = int(k * 20 * 1000)
                sfx_parts.append(
                    f"sine=frequency=65:duration=0.12,"
                    f"volume=0.016,adelay={delay_ms}|{delay_ms}[sfx{k}]")
                sfx_mix.append(f"[sfx{k}]")
            sfx_filter = ";".join(sfx_parts + [
                f"{''.join(sfx_mix)}amix=inputs={n_tick}:normalize=0,"
                f"lowpass=f=400[sfxmix]"])
            cmd2 = ["ffmpeg", "-y", "-v", "error", "-i", str(video_mp4),
                    "-i", args.audio, "-filter_complex",
                    f"{sfx_filter};[1:a]loudnorm=I=-16:TP=-1.5:LRA=11[am];"
                    f"[am][sfxmix]amix=inputs=2:normalize=0[aout]",
                    "-map", "0:v:0", "-map", "[aout]",
                    "-map_metadata", "-1", "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "128k", "-movflags", "+faststart",
                    "-shortest", args.output]
        r2 = subprocess.run(cmd2, capture_output=True, text=True, timeout=120)
        if r2.returncode != 0:
            print(f"❌ 音频混入失败: {r2.stderr[-300:]}")
            sys.exit(1)

    print(f"✅ 完成！输出: {args.output}")


if __name__ == "__main__":
    main()
