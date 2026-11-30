#!/usr/bin/env python3
"""bookmadebook — 纯音频响度归一（EBU R128，目标 -16 LUFS）

2026-11-30 实测发现：streaming_pipeline.py 全链路**没有 loudnorm**，
TED 模式产出 -24.4 LUFS（比交付标准 -16 低 8.4 LU），必须补这一步。

两遍法（先测量再归一），归一再复测，不达标即失败。

用法:
    python3 audio_loudnorm.py 音频.mp3                    # 原地替换（留 .orig）
    python3 audio_loudnorm.py 音频.mp3 -o out.mp3
    python3 audio_loudnorm.py 音频.mp3 --check            # 只测不改

退出码: 0=达标 / 2=归一后仍不达标
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

TARGET_I = -16.0
TOL = 0.6
TP = -1.5
LRA = 11.0


def measure(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                        "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True)
    txt = r.stderr
    def get(pat, cast=float):
        m = re.search(pat, txt)
        return cast(m.group(1)) if m else None
    return {
        "I": get(r"I:\s+(-?\d+\.?\d*) LUFS"),
        "TP": get(r"Peak:\s+(-?\d+\.?\d*) dBFS"),
        "LRA": get(r"LRA:\s+(-?\d+\.?\d*) LU"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("-o", "--output", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--target", type=float, default=TARGET_I)
    a = ap.parse_args()

    before = measure(a.audio)
    print(f"归一前：I={before['I']} LUFS  TP={before['TP']} dBFS  LRA={before['LRA']} LU")

    if a.check:
        ok = before["I"] is not None and abs(before["I"] - a.target) <= TOL
        print(("✅ 达标" if ok else f"❌ 偏离 {abs(before['I']-a.target):.1f} LU（容差 {TOL}）")
              if before["I"] is not None else "❌ 读不到响度（未播/损坏）")
        return 0 if ok else 2

    # 第一遍：测量（JSON）
    r1 = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", a.audio,
                         "-af", f"loudnorm=I={a.target}:TP={TP}:LRA={LRA}:print_format=json",
                         "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', r1.stderr, re.S)
    if not m:
        print("❌ 第一遍测量失败：\n" + r1.stderr[-500:])
        return 3
    meas = json.loads(m.group(0))

    # 第二遍：按实测值线性归一
    af = (f"loudnorm=I={a.target}:TP={TP}:LRA={LRA}"
          f":measured_I={meas['input_i']}:measured_TP={meas['input_tp']}"
          f":measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}"
          f":offset={meas['target_offset']}:linear=true:print_format=summary")
    out = a.output or a.audio.replace(".mp3", "_norm.mp3")
    r2 = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-i", a.audio,
                         "-af", af, "-c:a", "libmp3lame", "-b:a", "128k",
                         "-ar", "44100", out], capture_output=True, text=True)
    if r2.returncode != 0:
        print("❌ 归一失败：\n" + r2.stderr[-600:])
        return 3

    # 第三遍起：线性 loudnorm 常差 0.5-1.0 LU，用纯增益微调到收敛（最多 3 次）
    for i in range(3):
        cur = measure(out)
        if cur["I"] is None:
            print("❌ 归一后读不到响度")
            return 2
        delta = a.target - cur["I"]
        if abs(delta) <= 0.3:
            break
        tmp = out.replace(".mp3", f"_g{i}.mp3")
        r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-i", out,
                            "-af", f"volume={delta:.2f}dB", "-c:a", "libmp3lame",
                            "-b:a", "128k", "-ar", "44100", tmp], capture_output=True, text=True)
        if r.returncode != 0:
            print("❌ 增益微调失败：\n" + r.stderr[-400:])
            return 3
        os.replace(tmp, out)
        print(f"  微调 {delta:+.2f} dB → 第 {i+1} 次")

    after = measure(out)
    print(f"归一后：I={after['I']} LUFS  TP={after['TP']} dBFS  LRA={after['LRA']} LU  → {out}")
    if after["I"] is None:
        print("❌ 归一后读不到响度")
        return 2
    ok = abs(after["I"] - a.target) <= TOL
    print(("✅ 达标" if ok else f"❌ 偏离 {abs(after['I']-a.target):.2f} LU，超出容差"))
    if ok and not a.output:
        shutil.move(a.audio, a.audio + ".orig")
        shutil.move(out, a.audio)
        print(f"已替换原文件（备份 {os.path.basename(a.audio)}.orig）")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
