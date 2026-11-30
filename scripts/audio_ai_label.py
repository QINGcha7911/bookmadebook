#!/usr/bin/env python3
"""bookmadebook — 纯音频 AI 标识注入 + 交付校验

《人工智能生成合成内容标识办法》(2025-09-01) 要求：
  ① 显式标识：音频**结尾**有可听的 AI 声明（2026-11-30 用户定案：不放开头，避免吃掉开场钩子）
  ② 隐式标识：文件元数据里带 AIGC 标记

本脚本做两件事：
  - 把「本集由 AI 生成…」写进 ID3 元数据（title/comment/AIGC 字段）
  - 校验开头/结尾是否真的有语音声明（需配合 --asr 或人工；脚本只做文本与元数据核验）

用法:
    python3 audio_ai_label.py 音频.mp3 --script 讲书稿.txt --book 呼兰河传
    python3 audio_ai_label.py 音频.mp3 --script 讲书稿.txt --dry-run

退出码: 0=已标注且校验通过 / 2=校验不过（稿内无声明）
"""
import argparse
import json
import os
import subprocess
import sys

DECL = "本集由 AI 生成，仅为观点引用，版权归原作者所有。"
KEYS = ["AI生成", "AI 生成", "由AI", "由 AI"]


def ffprobe_dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--script", required=True)
    ap.add_argument("--book", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    with open(a.script, encoding="utf-8") as f:
        raw = f.read().lstrip("\ufeff")

    has_decl = any(k in raw for k in KEYS)
    dur = ffprobe_dur(a.audio)
    print(f"音频：{a.audio}  {dur/60:.1f} min")
    print(f"稿内 AI 声明：{'✅ 有' if has_decl else '❌ 无'}")

    if not has_decl:
        print("❌ 稿内没有 AI 声明句 → 先在稿末加：\n   " + DECL)
        print("   （声明句必须进 TTS，元数据不能代替可听声明）")
        return 2

    if a.dry_run:
        print("dry-run：不改文件")
        return 0

    title = f"{a.book}（AI 生成解读）" if a.book else "AI 生成解读"
    out = a.audio.replace(".mp3", "_labeled.mp3")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", a.audio, "-c", "copy",
           "-metadata", f"title={title}",
           "-metadata", f"comment={DECL}",
           "-metadata", "AIGC=AI-generated",
           "-metadata", "AIGC:label=explicit+implicit",
           "-metadata", "encoded_by=bookmadebook",
           out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("❌ ffmpeg 失败：" + r.stderr[-500:])
        return 3

    # 读回验证
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format_tags", "-of", "json", out],
                       capture_output=True, text=True)
    tags = json.loads(p.stdout or "{}").get("format", {}).get("tags", {})
    ok = "AIGC" in tags or "aigc" in {k.lower() for k in tags}
    print(f"输出：{out}  {os.path.getsize(out)/1024/1024:.1f} MB")
    print("元数据 AIGC 标记：" + ("✅ 已写入" if ok else "❌ 缺失"))
    print("tags: " + json.dumps(tags, ensure_ascii=False))
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
