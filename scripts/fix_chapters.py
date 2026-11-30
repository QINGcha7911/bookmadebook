#!/usr/bin/env python3
"""重写成片的 ID3 章节标记（只认 `# 标题` 行，时间取该章首段的真实偏移）。

用法:
    python3 fix_chapters.py <讲书稿.txt> <成片.mp3> [concat_list.txt]

不给 concat_list 时按章序比例估算时间（±1%），给了则逐段 ffprobe 精确对齐。
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, "/root/.hermes/skills/productivity/bookmadebook/scripts")

from streaming_pipeline import extract_chapters_from_text, add_chapter_markers  # noqa: E402
from ted_director import parse_annotations  # noqa: E402


def dur_of(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", p], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def main():
    script, audio = sys.argv[1], sys.argv[2]
    concat = sys.argv[3] if len(sys.argv) > 3 else None
    text = open(script, encoding="utf-8").read()
    blocks = parse_annotations(text)
    segs = [b.text for b in blocks]

    durations, offsets = [], []
    if concat and Path(concat).exists():
        entries = [l.strip()[6:-1] for l in open(concat, encoding="utf-8")
                   if l.strip().startswith("file ")]
        # 只保留人声段（去掉 silence_* 与声明段），与 blocks 一一对应
        voice = [e for e in entries if "silence" not in e and "decl" not in e]
        cursor = 0.0
        for e in entries:
            d = dur_of(e)
            if "silence" not in e and "decl" not in e:
                offsets.append(cursor)
                durations.append(d)
            cursor += d
        if len(voice) != len(segs):
            print(f"⚠️ 段数不匹配（人声 {len(voice)} vs 块 {len(segs)}）→ 退回比例估算")
            durations, offsets = [], None
        else:
            print(f"逐段对齐：{len(voice)} 段，总时长 {cursor:.1f}s")
    if not offsets:
        durations, offsets = [], None

    chapters = extract_chapters_from_text(text, segs, durations, offsets)
    total = dur_of(audio) or (offsets[-1] + durations[-1] if offsets else 0)
    add_chapter_markers(Path(audio), chapters, total)
    print(f"\n章节 {len(chapters)} 个：")
    for c in chapters:
        print(f"  {c['start']/60:6.2f} min  {c['title']}")


if __name__ == "__main__":
    main()
