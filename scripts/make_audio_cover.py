#!/usr/bin/env python3
"""生成音频专辑封面 1400×1400（纯本地 Pillow，无需外部 API）。"""
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W = H = 1400
SERIF = "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"
SANS = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


def font(path, size, index=2):
    try:
        return ImageFont.truetype(path, size, index=index)
    except Exception:
        return ImageFont.truetype(path, size)


def gradient():
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    top, bot = (26, 24, 21), (48, 36, 26)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    return img


def glow(img, cx, cy, r, color=(196, 150, 92), strength=52):
    layer = Image.new("L", (W, H), 0)
    ImageDraw.Draw(layer).ellipse([cx - r, cy - r, cx + r, cy + r], fill=strength)
    layer = layer.filter(ImageFilter.GaussianBlur(r // 2))
    img.paste(Image.new("RGB", (W, H), color), (0, 0), layer)


def main(out):
    img = gradient()
    glow(img, 700, 620, 620)
    d = ImageDraw.Draw(img)

    ink, gold, dim = (243, 235, 223), (176, 138, 90), (150, 140, 128)

    # 顶部系列标签
    d.text((120, 120), "名 著 精 读", font=font(SANS, 42, 2), fill=gold)
    d.line([(120, 200), (300, 200)], fill=gold, width=3)

    # 书名（主视觉）
    f_title = font(SERIF, 250, 2)
    d.text((112, 420), "骆驼祥子", font=f_title, fill=ink)

    # 细分隔线
    d.line([(120, 760), (420, 760)], fill=gold, width=4)

    # 作者 + 钩子
    d.text((120, 800), "老 舍", font=font(SERIF, 78, 2), fill=gold)
    f_sub = font(SANS, 54, 2)
    d.text((120, 930), "一个人三次站起来，", font=f_sub, fill=(206, 195, 180))
    d.text((120, 1004), "第四次就不肯了。", font=f_sub, fill=(206, 195, 180))

    # 底部信息
    f_meta = font(SANS, 34, 2)
    d.text((120, 1170), "第 1 集  ·  9 分钟  ·  三起三落", font=f_meta, fill=dim)
    d.text((120, 1230), "本集由 AI 生成，内容为作品解读与引用", font=font(SANS, 30, 2), fill=(120, 112, 104))

    # 右下角印记
    d.rectangle([W - 190, H - 190, W - 120, H - 120], outline=gold, width=3)
    d.text((W - 174, H - 176), "壹", font=font(SERIF, 44, 2), fill=gold)

    img.save(out, "PNG")
    print("saved", out, img.size)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/cover.png")
