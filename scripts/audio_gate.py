#!/usr/bin/env python3
"""bookmadebook — 纯音频单集门禁 (audio gate)

2026-11-29 用户定案「bookmadebook 只做纯音频」后新增。替代视频链的全部门禁，
只校验「单集音频稿」这一件事：时长（自由）、开场钩子、起伏结构、信息密度、结尾钩子、
AI 标识、章节/金句计数。

用法:
    python3 audio_gate.py 讲书稿.txt
    python3 audio_gate.py 讲书稿.txt --book 呼兰河传 --wan 11.0
    python3 audio_gate.py 讲书稿.txt --json

退出码: 0=通过(可含 WARN) / 2=硬拦(禁进 TTS)
"""
import argparse
import json
import re
import sys

AI_DECL_HINT = "本集由 AI 生成，仅为观点引用，版权归原作者所有。"
SPEED = 3.7          # 字/秒，TED 模式实测口径（2026-11-30《骆驼祥子》：2003字→546s=3.67字/秒）
                     # 纯朗读 edge-tts 默认约 4.4 字/秒；情绪标注降速后实测 3.67，用 --speed 可覆盖
# 2026-11-30 用户定案：**时长自由选择**，不再硬性卡 6–16 分钟。
# 保留 3 分钟下限（防半成品/误交）；16 分钟以上只提示完播率，不拦。
# 信息密度窗口随时长自适应：短稿 90s、中长 150s、超长 180s——否则长篇必然误判空洞。
MIN_MIN = 3.0
SOFT_MAX_MIN = 16.0      # 超过只 WARN（完播率提示）
WINDOW_SEC = 90.0        # 默认窗口，实际由 window_seconds(mins) 决定

# 开头 40 字禁语（开场介绍句）
BAD_OPEN = ["大家好", "今天推荐", "今天给大家", "我们来读", "让我们来",
            "今天要讲", "今天我们来", "这本书叫"]
# 正文禁词（会被 TTS 念出来 / 破坏叙事）
BAD_BODY = ["本章", "前面说过", "正如刚才", "如上所述", "接下来我们"]
# 结尾钩子词（系列连载）
HOOK_WORDS = ["下一集", "下集", "下次", "接下来", "下回", "明天", "后面",
              "再讲", "往下"]
# 高能 / 低能 情绪词根（子串匹配，兼容「苍凉、温暖」这种复合标注）
HIGH_STEM = ["激昂", "爆发", "激动", "震撼", "感叹", "紧张", "愤怒", "坚定", "欣喜",
             "喜悦", "兴奋", "亢奋", "热烈", "明亮", "辽阔", "豪迈", "悲壮", "雀跃",
             "澎湃", "高亢", "张扬", "期待", "好奇", "震撼", "释然"]
LOW_STEM = ["低沉", "悲伤", "悲凉", "苍凉", "轻声", "神秘", "平静", "沉静", "温柔",
            "疑惑", "无奈", "压抑", "疲惫", "克制", "含蓄", "怜惜", "忧虑", "哀伤",
            "惋惜", "沉默", "迟疑", "担忧", "忧伤", "踏实", "忠诚", "坚韧"]


def load(path):
    with open(path, encoding="utf-8") as f:
        return f.read().lstrip("\ufeff")


def spoken_text(raw):
    """口播文本：整行丢弃标注行/标题行；【金句】引号内容保留要念的字。"""
    keep = []
    for line in raw.split("\n"):
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            continue
        # 【画面：…】整行是画面标注，不是口播 → 整行丢弃
        if re.match(r'^(【画面|【场景)', s):
            continue
        if re.match(r'^【金句】', s):
            m = re.search(r'[「“](.+?)[」”]', s)
            keep.append(m.group(1) if m else re.sub(r'【[^】]*】', '', s))
            continue
        # 行内情绪/停顿标注 → 只剥掉标注本身，保留后面的口播文字
        rest = re.sub(r'【[^】]*】', '', s).strip()
        if rest:
            keep.append(rest)
    return "\n".join(keep)


def spoken_chars(txt):
    return len(re.findall(r'[\u4e00-\u9fff]', txt))


def window_seconds(mins):
    """信息密度窗口随时长自适应。"""
    if mins <= 20:
        return 90.0
    if mins <= 45:
        return 150.0
    return 180.0


def check_duration(hz):
    """时长自由：只卡下限，不设上限。"""
    mins = hz / SPEED / 60.0
    ok = mins >= MIN_MIN
    if not ok:
        return False, f"口播汉字 {hz} → {mins:.1f} min，低于 {MIN_MIN:.0f} min 下限（疑似半成品）"
    if mins > SOFT_MAX_MIN:
        return True, (f"口播汉字 {hz} → {mins:.1f} min（长表单集，≥{SOFT_MAX_MIN:.0f} min "
                      f"完播率通常低于短集，仅提示不拦）")
    return True, f"口播汉字 {hz} → {mins:.1f} min（自由时长，≥{MIN_MIN:.0f} min）"


def has_concrete(win):
    """窗内是否有具体信息：数字 / 引号对白 / 数量词 / 年月日。"""
    if re.search(r'\d', win):
        return True
    if re.search(r'[「“][^」”]{4,}[」”]', win):
        return True
    if re.search(r'[一二三四五六七八九十百千万几两]\s*[个只岁年月日天里米块条件次遍分秒]', win):
        return True
    if re.search(r'(那年|那天|那时|那年冬天|小时|分钟|公里|层楼|块钱|毛钱)', win):
        return True
    return False


def check_density(txt, hz):
    txt = re.sub(r'\s', '', txt)
    win_s = window_seconds(hz / SPEED / 60.0)
    need = int(win_s * SPEED)        # 90s 窗 ≈ 333 汉字；150s ≈ 555；180s ≈ 666
    wins = [txt[i:i + need] for i in range(0, len(txt), need)]
    wins = [w for w in wins if spoken_chars(w) >= need * 0.4]
    if not wins:
        return False, "无法切窗（口播太少）→ 按未通过处理"
    empty = [i for i, w in enumerate(wins) if not has_concrete(w)]
    rate = len(empty) / len(wins)
    ok = rate <= 0.30
    return ok, (f"{len(wins)} 个 {win_s:.0f}s 窗，空窗 {len(empty)} 个（{rate*100:.0f}%，"
                f"上限 30%）")


def check_emotion(raw):
    labels = [e.strip() for e in re.findall(r'【情绪[:：]\s*([^】]+)】', raw)]
    atoms = []
    for lb in labels:
        atoms += [a.strip() for a in re.split(r'[、，,/／·\s]+', lb) if a.strip()]
    kind = set(atoms)
    detail = f"标注 {len(labels)} 处 / 情绪词 {len(kind)} 种"
    if len(labels) < 10:
        return False, detail + "（要求 ≥10 处）"
    if len(kind) < 4:
        return False, detail + "（要求 ≥4 种，否则全文一个调）"
    top = max(atoms.count(a) for a in kind)
    if top / len(atoms) > 0.5:
        return False, detail + f"（最高占比 {top/len(atoms)*100:.0f}%，>50% 单调）"
    hi = [a for a in atoms if any(k in a for k in HIGH_STEM)]
    lo = [a for a in atoms if any(k in a for k in LOW_STEM)]
    if len(hi) < 2 or len(lo) < 2:
        return False, detail + f"（高能 {len(hi)} / 低能 {len(lo)}，各需 ≥2 才有起伏）"
    return True, detail + f"（高能 {len(hi)} / 低能 {len(lo)} ✓ 有起伏）"


def main():
    global SPEED
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("--book", default="")
    ap.add_argument("--speed", type=float, default=SPEED,
                    help="口播字/秒（默认 3.7=TED 实测；纯朗读可用 4.4）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    SPEED = a.speed

    raw = load(a.script)
    body = spoken_text(raw)
    hz = spoken_chars(body)
    head = re.sub(r'\s', '', body)[:40]
    tail = re.sub(r'\s', '', body)[-120:]

    rows = []

    ok, msg = check_duration(hz)
    rows.append(("时长（自由）", ok, "FAIL" if not ok else "PASS", msg))

    hit = [w for w in BAD_OPEN if w in head]
    rows.append(("开场钩子", not hit, "FAIL" if hit else "PASS",
                 f"前 40 字命中禁语 {hit}" if hit else "前 40 字无介绍句 ✓"))

    ok, msg = check_emotion(raw)
    rows.append(("情绪起伏", ok, "FAIL" if not ok else "PASS", msg))

    ok, msg = check_density(body, hz)
    rows.append(("信息密度", ok, "FAIL" if not ok else "PASS", msg))

    hook = [w for w in HOOK_WORDS if w in tail]
    rows.append(("结尾钩子", bool(hook), "PASS" if hook else "WARN",
                 f"末 120 字含 {hook[0]} ✓" if hook else "末 120 字无下集钩子（单集完结可忽略）"))

    bad = [w for w in BAD_BODY if w in body]
    rows.append(("正文禁词", not bad, "FAIL" if bad else "PASS",
                 f"命中 {bad}" if bad else "无 本章/前面说过/正如刚才 ✓"))

    # 2026-11-30 用户定案：AI 声明只放**结尾**，不放开头（开头留给 TED 钩子）
    tail200 = re.sub(r"\s+", "", raw)[-260:]
    ai = ("AI生成" in tail200 and ("版权归原作者" in tail200 or "版权归原" in tail200))
    rows.append(("AI 标识(结尾)", ai, "FAIL" if not ai else "PASS",
                 "稿末含「AI 生成 + 版权归原作者」✓" if ai
                 else "稿末缺 AI 声明尾句（须为「" + AI_DECL_HINT + "」）"))

    nch = len([l for l in raw.split("\n") if l.strip().startswith("# ")])
    rows.append(("章节数", 2 <= nch <= 8, "WARN" if not (2 <= nch <= 8) else "PASS",
                 f"单井号章节 {nch} 个" + ("" if 2 <= nch <= 8 else "（建议 2–8）")))

    ngold = len(re.findall(r'【金句】', raw))
    mins = hz / SPEED / 60.0
    # 金句密度随时长放宽（长表单集不能只有 5 条金句撑 45 分钟）
    if mins < 13:
        lo, hi = 4, 6
    elif mins <= 20:
        lo, hi = 5, 7
    elif mins <= 45:
        lo, hi = 6, 10
    else:
        lo, hi = 8, 14
    rows.append(("金句数", lo <= ngold <= hi, "WARN" if not (lo <= ngold <= hi) else "PASS",
                 f"{ngold} 条（本档要求 {lo}–{hi}）"))

    fails = [r for r in rows if r[2] == "FAIL"]
    warns = [r for r in rows if r[2] == "WARN"]

    if a.json:
        print(json.dumps({"script": a.script, "book": a.book, "spoken_chars": hz,
                          "minutes": round(mins, 2),
                          "rows": [{"item": r[0], "ok": r[1], "level": r[2],
                                    "detail": r[3]} for r in rows],
                          "fail": len(fails), "warn": len(warns),
                          "result": "FAIL" if fails else "PASS"},
                         ensure_ascii=False, indent=2))
    else:
        print(f"\n=== audio_gate · {a.script}" + (f" · 《{a.book}》" if a.book else "") + " ===")
        for item, _ok, lv, detail in rows:
            mark = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌"}[lv]
            print(f"{mark} {item:<8} {detail}")
        print(f"\n口播 {hz} 汉字 ≈ {mins:.1f} min ｜ FAIL {len(fails)} ｜ WARN {len(warns)}")
        print("结论：" + ("❌ 禁止进 TTS" if fails else "✅ 可进 TTS"))

    return 2 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
