# -*- coding: utf-8 -*-
"""生成应用图标 assets/app.ico（深色圆角底 + 天蓝声波 + 字母 E）。"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets")
os.makedirs(OUT, exist_ok=True)

S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# 圆角深色底
d.rounded_rectangle((16, 16, S - 16, S - 16), radius=110, fill=(15, 26, 46, 255), outline=(38, 61, 92, 255), width=8)
# 天蓝渐变圆
for i in range(150, 0, -1):
    t = i / 150.0
    r, g, b = int(56 + (125 - 56) * (1 - t)), int(189 + (211 - 189) * (1 - t)), int(248 + (252 - 248) * (1 - t))
    d.ellipse((S // 2 - i - 18, S // 2 - i - 18, S // 2 + i + 18, S // 2 + i + 18), fill=(r, g, b, 255))

# 声波条（深色）
bars = [52, 110, 168, 110, 52]
bw = 22
gap = 18
total = len(bars) * bw + (len(bars) - 1) * gap
x0 = (S - total) // 2
for i, h in enumerate(bars):
    x = x0 + i * (bw + gap)
    y0 = S // 2 - h // 2
    d.rounded_rectangle((x, y0, x + bw, y0 + h), radius=bw // 2, fill=(8, 17, 31, 255))

img.save(os.path.join(OUT, "app.png"))
img.save(os.path.join(OUT, "app.ico"), sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("icon saved:", os.path.join(OUT, "app.ico"))