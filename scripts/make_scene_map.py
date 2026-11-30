#!/usr/bin/env python3
"""按讲书稿生成「章节 → 素材目录」映射表（生产班/单跑的通用工具）

用法:
  python3 scripts/make_scene_map.py \\
      --script   bookmadebook-output/讲书稿_深夜食堂.txt \\
      --available assets/scenes/book_深夜食堂_available.json \\
      --scene-root assets/scenes/book_深夜食堂 \\
      --out      assets/scenes/book_深夜食堂_scene_map.json

available.json 结构（由门禁产出）: {"<场景目录>": ["01.mp4", ...], ...}

映射优先级:
  1) 【画面：...】里直接写了场景目录名（如 "empty_bar_counter —— 空无一人的木吧台"）
  2) 中文关键词兜底表（--keywords 可传自定义 JSON 覆盖/补充）
  3) 章节标题里的关键词
  4) 兜底：全片最通用的几个目录（保证每章至少 N 个目录，N 由 --min-dirs 控制，默认 3）

校验：每章必须映射到 ≥ --min-dirs 个可用目录；引用的目录必须都在 available 里。
"""
import argparse, json, os, re, sys
from collections import OrderedDict

DEFAULT_KEYWORDS = {
    # 通用兜底（各书可覆盖）
    "夜": ["night_street_empty", "street_lamp"], "街": ["night_street_empty", "night_street"],
    "巷": ["alley_night"], "后巷": ["alley_night"], "灯": ["lantern", "street_lamp"],
    "暖帘": ["noren_curtain"], "店": ["izakaya_night", "small_diner_japan"],
    "吧台": ["empty_bar_counter", "izakaya_alt"], "食堂": ["empty_bar_counter", "izakaya_alt"],
    "店内": ["empty_bar_counter"], "房间": ["shoji_window_light_b", "shoji_light"],
    "榻榻米": ["shoji_window_light_b"], "窗": ["shoji_window_light_b", "rain_window"],
    "饭": ["rice_bowl_still", "rice_wooden_table"], "白饭": ["rice_bowl_still"],
    "猫饭": ["rice_bowl_still", "rice_steam_bowl"], "茶泡饭": ["ochazuke_bowl_still", "teapot_cup_still"],
    "茶": ["teapot_cup_still", "miso_bowl_top"], "汤": ["miso_soup_pot", "miso_soup"],
    "味噌": ["miso_soup_pot", "miso_bowl_top"], "锅": ["miso_soup_pot", "kitchen_night_steam"],
    "厨房": ["kitchen_night_steam"], "蛋": ["tamagoyaki"], "玉子": ["tamagoyaki"],
    "香肠": ["sausage_pan"], "烤": ["yakitori_skewers", "grilled_fish_japan"],
    "酒": ["sake_bottle_japan", "glass_table"], "啤酒": ["beer_glass_night"],
    "杯": ["glass_table", "beer_glass_night"], "料理": ["food", "food_table", "tempura"],
    "雨": ["rain_window", "rain_glass"], "车窗": ["train_window"], "电车": ["station_platform", "last_train_platform"],
    "站台": ["station_platform", "last_train_platform"], "便利店": ["konbini_shelf", "konbini_night"],
    "庭院": ["garden"], "四季": ["garden"],
    "小菜": ["small_side_dishes"], "碗": ["two_bowls", "food_table"],
}


CHAP_HEAD = re.compile(r"^(第[一二三四五六七八九十百零〇0-9]+[章節节]|开场|序幕|尾声|结尾)")
META_HEAD = re.compile(r"^(体量[:：]|体量\b)")


def parse_script(path):
    """→ [(章节标题, [画面行...])]

    ⚠️ 2026-09-27 修（备稿班实测，两处幽灵章节）：
    旧逻辑「任意 `#` 行 = 一个章节」在新旧两种写法的现版讲书稿上都会多出幽灵章节：
      · 旧格式 `# 书名` + `## 开场/第X章/尾声` ⇒ 书名被当第 1 章（《张居正大传》手删过一次）
      · 新格式 `## 书名` / `## 体量：…`（fba8de1 归一后）+ `# 开场/第X章/尾声` ⇒ 多 2 章
    后果：scene_map 章数 > 合成用稿单井号节数 ⇒ compose_book.split_chapters_by_heading
          报「标题数 N ≠ scene_map M」**exit 2**，整班卡住。
    修法：**章节只认章标题文本**（开场/第X章/尾声…）；存在显式章标题时，其余 `#` 行视作元信息。
    """
    txt = open(path, "rb").read().decode("utf-8-sig", errors="replace")
    lines = txt.splitlines()

    def _title(s):
        return re.sub(r"^#+\s*", "", s.strip())

    explicit = {i for i, l in enumerate(lines)
                if l.strip().startswith("#") and CHAP_HEAD.match(_title(l))
                and not META_HEAD.match(_title(l))}

    chapters, cur = [], ("开场", [])
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("#") and (i in explicit or not explicit):
            if cur[1] or cur[0] != "开场":
                chapters.append(cur)
            cur = (_title(s), [])
        elif s.startswith("【画面"):
            cur[1].append(s)
    chapters.append(cur)
    return [(t, f) for t, f in chapters if t or f]


def pick(shots, avail, keywords, slot_names):
    """从画面标注里取目录。
    权威来源 = 标注行里直接写出的目录名（【画面：xxx —— 描述】）。
    只有当整行都找不到目录名时，才退到中文关键词兜底——并且只看方括号后的描述部分，
    避免「料理」「汤」这类词误触发。"""
    out, seen = [], set()
    for sh in shots:
        hit = [d for d in slot_names if d in sh]
        # 去掉被更长目录名包含的短名（food 是 food_table 的子串，不该被同时命中）
        hit = [d for d in hit if not any(d != e and d in e for e in hit)]
        # 2026-09-16：行内点名的目录必须真的在 available 里且非空，否则本行作废走关键词兜底
        hit = [d for d in hit if d in avail and avail.get(d)]
        if hit:
            for d in hit:                       # 行内已指明目录 → 直接采用，不再兜底
                if d not in seen:
                    seen.add(d); out.append(d)
            continue
        desc = re.sub(r"^【[^】]*】", "", sh)     # 去掉标注头，只用描述部分做关键词匹配
        for kw, dirs in keywords.items():
            if kw in desc:
                for d in dirs:
                    if d in avail and d not in seen:
                        seen.add(d); out.append(d)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--available", required=True)
    ap.add_argument("--scene-root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--keywords", help="自定义关键词表 JSON（会与默认表合并，同名覆盖）")
    ap.add_argument("--min-dirs", type=int, default=3)
    ap.add_argument("--fallback", help="兜底目录（逗号分隔），每章不足 min-dirs 时按序补")
    ap.add_argument("--excluded-count", type=int, default=0)
    a = ap.parse_args()

    avail = json.load(open(a.available, encoding="utf-8"))
    slot_names = sorted(avail, key=len, reverse=True)      # 长名优先，避免子串误配
    kw = dict(DEFAULT_KEYWORDS)
    if a.keywords and os.path.exists(a.keywords):
        kw.update(json.load(open(a.keywords, encoding="utf-8")))

    chapters = parse_script(a.script)
    scene_map, warn = [], []
    # 预扫：每个目录被哪些章「显式标注」过（2026-09-25 加）
    # 兜底填充不得抢占**别的章**标注的目录，否则后续章节自己标注的目录会被顶掉；
    # 同时兜底本身也跨章不重复，避免同一个「烛火」被 6 个章共用（同款镜头反复出现）。
    annotated_by = {}
    for i, (t, shots) in enumerate(chapters):
        for s in shots:
            m = re.search(r"【画面[:：]\s*([A-Za-z0-9_]+)", s)
            if m:
                annotated_by.setdefault(m.group(1), set()).add(i)
    _pad_used = set()

    def _fillable(d, i, dirs):
        return (d in avail and avail.get(d) and d not in dirs
                and d not in _pad_used and not (annotated_by.get(d, set()) - {i}))

    for i, (title, shots) in enumerate(chapters):
        dirs = pick(shots, avail, kw, slot_names)
        if len(dirs) < a.min_dirs:                          # 兜底：补全最通用的目录
            for d in (a.fallback.split(",") if a.fallback else
                      ["night_street_empty", "street_lamp", "empty_bar_counter",
                       "miso_soup_pot", "glass_table", "garden"]):
                d = d.strip()
                if _fillable(d, i, dirs):
                    dirs.append(d)
                    _pad_used.add(d)
                if len(dirs) >= a.min_dirs:
                    break
        if len(dirs) < a.min_dirs:
            # 2026-09-16：书名专属池的兜底——按可用段数从多到少补，保证每章都够 min_dirs
            for d in sorted(avail, key=lambda x: -len(avail[x])):
                if _fillable(d, i, dirs):
                    dirs.append(d)
                    _pad_used.add(d)
                if len(dirs) >= a.min_dirs:
                    break
        # 最后放行：实在没有「干净」目录可用时，允许复用未被标注的目录（只求凑够 min_dirs）
        if len(dirs) < a.min_dirs:
            for d in sorted(avail, key=lambda x: -len(avail[x])):
                if d in avail and avail.get(d) and d not in dirs and not (annotated_by.get(d, set()) - {i}):
                    dirs.append(d)
                if len(dirs) >= a.min_dirs:
                    break
        if len(dirs) < a.min_dirs:
            warn.append(f"{title}: 仅 {len(dirs)} 个目录")
        scene_map.append([title, dirs])

    # 跨章节去重：同一素材目录尽量只出现在一个章节，避免同款画面在片子里重复出现
    # ⚠️ 2026-09-25 修（《张居正大传》实测）：**本章【画面】明确标注的目录不得被去重掉**。
    #    旧逻辑是「先来先占」，前面的章节（尤其没有标注的 `#` 书名章）靠兜底填充把目录占住，
    #    后面章节**自己标注的**目录反被剔除 → 画面与文稿脱节
    #    （本片：第三章标注的 ancient_document_scroll 被书名章兜底吃掉）。
    #    修法：本章标注的目录一律保留；只有兜底/关键词补进来的目录参与跨章去重。
    _used = set()
    for i, (title, dirs) in enumerate(scene_map):
        own = set()
        for s in chapters[i][1]:
            m = re.search(r"【画面[:：]\s*([A-Za-z0-9_]+)", s)
            if m:
                own.add(m.group(1))
        keep = [d for d in dirs if d in own or d not in _used]
        if len(keep) >= a.min_dirs:
            scene_map[i] = [title, keep]
            _used.update(keep)
        else:
            _used.update(dirs)

    result = {
        "script": a.script,
        "scene_root": a.scene_root,
        "available": avail,
        "scene_map": scene_map,
        "excluded_count": a.excluded_count,
    }
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    total = sum(len(v) for v in avail.values())
    print(f"章节 {len(scene_map)} 章 | 可用素材 {total} 段 / {len(avail)} 个目录")
    for t, d in scene_map:
        print(f"  {t[:34]:36s} → {len(d)} 目录: {', '.join(d[:6])}{' ...' if len(d) > 6 else ''}")
    if warn:
        print("\n⚠️ 警告:"); [print("  -", w) for w in warn]
    print("\n已写:", out)


if __name__ == "__main__":
    main()
