[![EN](README_EN.md)](README_EN.md) ｜ [中文](README.md)

# 🎧 Bookmadebook — Turn a book into a listenable deep-dive episode

> **Audio-only** book deep-dive skill (works with Hermes Agent / Claude Code / Codex)
> One sentence → script → hard gates → TTS → loudness → AI disclosure → cover + chapters

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://python.org)
[![Duration](https://img.shields.io/badge/duration-3%E2%80%93120%20min-green.svg)](#-any-duration-you-ask-for)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

---

## What it is

Not a reading app — a **programmable narration pipeline**:

- You give a book title and a target duration (3 min to 2 h, your call)
- It writes a TED-style script (hook in the first sentence, one concrete fact every 2.5 min)
- Nine hard gates check duration / hook / density / emotional range / golden lines / banned phrases / AI disclosure
- edge-tts renders audio → EBU R128 normalized to **−16 LUFS** → 22-character AI disclosure → AIGC metadata + real chapter marks
- Output: MP3 + script + 1400×1400 cover + title/description + QC report

No manual editing. Cold render: ~2 min for a 9-minute episode, ~6.5 min for 45 minutes.

---

## 🎧 Listen

| Sample | Style | Length | Notes |
|--------|-------|--------|-------|
| [Camel Xiangzi · 45 min](https://github.com/QINGcha7911/bookmadebook/releases/latest) | TED long-form | 44 min | 8 chapters, −16.4 LUFS |
| [Camel Xiangzi · Ep.1](examples/骆驼祥子-9分钟.mp3) | TED single | 9 min | Series default |
| [To Live · TED](examples/活着-TED演讲版.mp3) | TED | 9 min | Emotion layer + pauses |
| [The Little Prince · bedtime](examples/小王子-儿童睡前版.mp3) | Kids | 2.5 min | Slow + content filter |

All samples are real productions, not demos.

---

## 📏 Any duration you ask for

Gate only enforces a **3-minute floor** to reject half-finished drafts. No upper bound.

| Duration | Spoken chars (@3.7 ch/s) | Structure |
|---|---|---|
| 3–8 min | 670–1,780 | one thread, one turn |
| 9–16 min | 2,000–3,550 | 2 turns + 1 climax (series default) |
| 17–30 min | 3,770–6,660 | 3 turns, 3–4 chapters |
| 31–45 min | 6,880–10,000 | 4 turns, 5–6 chapters, **2 minor climaxes** |
| 46–90 min | 10,200–20,000 | audiobook-style "volumes" |

Density windows adapt to length (90 s / 150 s / 180 s), otherwise long-form is always misjudged as "empty".

---

## 📊 Measured: 45-minute long-form (2026-11-30)

| Metric | Value |
|---|---|
| Script | 11,259 chars total / 9,830 spoken → **0 FAIL / 0 WARN** |
| Output | 2,648.8 s = **44.13 min**, 190 blocks concatenated, 0% drift |
| Loudness | **−16.4 LUFS**, LRA 3.8 LU |
| Chapters | 8 real chapters with true offsets |
| Compliance | no opening disclosure, 22-char AI line at 43:59, AIGC tags written |

---

## ⚙️ Pipeline

```
script.md
   ├─ audio_gate.py          nine hard gates
   ├─ ted_director.py        block splitting + emotion table + voice-consistency smoothing
   ├─ streaming_pipeline.py  edge-tts synthesis → concat → chapters (3-level cache)
   ├─ audio_loudnorm.py      EBU R128 two-pass → −16 LUFS
   ├─ audio_ai_label.py      22-char disclosure + AIGC metadata
   ├─ fix_chapters.py        rewrite real chapter marks without re-rendering
   └─ make_audio_cover.py    1400×1400 cover, pure Pillow
```

**Voice consistency rule** (learned the hard way): pitch is identity, not emotion. Every block is generated with `pitch=+0Hz` and `volume=+0%`; adjacent rate changes are clamped to ±2%; blocks under 40 chars are merged. Emotion is carried by rate and pauses only.

---

## 🚀 Quick start

```bash
git clone https://github.com/QINGcha7911/bookmadebook.git ~/.hermes/skills/productivity/bookmadebook
pip install edge-tts mutagen pillow faster-whisper
sudo apt install ffmpeg        # macOS: brew install ffmpeg
```

```bash
python3 scripts/audio_gate.py script.md --book "Book Title"
python3 scripts/streaming_pipeline.py -f script.md -o out.mp3 --voice zh-CN-YunjianNeural --style ted --mode full
python3 scripts/audio_loudnorm.py out.mp3
python3 scripts/audio_ai_label.py out.mp3 --script script.md --book "Book Title"
python3 scripts/fix_chapters.py script.md out_labeled.mp3
python3 scripts/make_audio_cover.py cover.png "Book" "Author" "sub" "line2" "9 min"
```

---

## ✅ Compliance

- AI disclosure **only at the end**, 22 Chinese characters
- ID3 `AIGC=AI-generated` + `AIGC:label=explicit+implicit`
- Cover carries the same disclosure line
- Paid albums are framed as "deep-dive / interpretation", never as unabridged narration

---

## 🚧 Limits

- **No video**: the v2.2 video pipeline is legacy, kept but unmaintained
- **File size**: a 45-min episode is ~40 MB — too big for chat apps, use cloud storage
- **TTS**: relies on Microsoft's public edge endpoint; retry when rate-limited
- **No piracy**: interpretations quote and comment; sources are public domain / public info / user-owned copies

---

## 🗓️ Changelog

| Date | Version | Notes |
|---|---|---|
| 2026-11-30 | v2.7.0 | 🎧 Repositioned as **audio-only**: removed the 16-minute cap; adaptive density windows; **fixed inconsistent voice** (pitch/volume zeroed, ±2% rate clamp, short blocks merged); **fixed chapter marks** (was one-chapter-per-block → 190 fake chapters; now `#` headings with true offsets); added `fix_chapters.py`; 45-min long-form verified |
| 2026-09-27 | v2.6.0 | Pipeline optimization, VL cost audit, QC suite |
| 2026-08-16 | v2.2.1 | Performance fixes |
| 2026-08-14 | v2.2.0 | Video composer (legacy, unmaintained) |

---

## 📄 License

[MIT](LICENSE) © 2026 QINGcha7911
