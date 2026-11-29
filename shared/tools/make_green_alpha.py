#!/usr/bin/env python3
"""把纯绿幕视频抽出的帧序列转成透明底 PNG 序列帧。

用法:
    python3 shared/tools/make_green_alpha.py <绿幕帧目录> shared/assets/cat_alpha

原理:
  * 绿幕颜色稳定（约 RGB 155,201,130），用「绿色优势」g - max(r,b) 做色度键：
    背景 ≈ 46，白猫/描边/影子 ≤ 6，中间值即抗锯齿半透明边缘，
    因此可以直接得到连续 alpha，无需二值化，边缘天然平滑。
  * 用多帧中值背景做反混合（unpremultiply）+ 去绿溢色，消除白猫绿边。
  * 棕色地面线是静止的装饰线，透明后会悬在空中，按「暖色 + 静态」剔除。
  * 清掉压缩噪点形成的孤立小连通域。
"""
import glob
import os
import shutil
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

S3 = np.ones((3, 3), dtype=bool)


def load_rgb(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float32)


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    src, dst = sys.argv[1], sys.argv[2]
    files = sorted(glob.glob(os.path.join(src, "f*.png")))
    if not files:
        sys.exit(f"未在 {src} 找到 f*.png 帧")

    # 多帧中值：绿幕逐像素的真实颜色（含光照渐变）以及静止的地面线
    sample = files[::8]
    bg = np.median(np.stack([load_rgb(p) for p in sample]), axis=0)
    bg_excess = float(np.median(bg[..., 1] - np.maximum(bg[..., 0], bg[..., 2])))
    print(f"帧数 {len(files)}  中值背景绿优势 {bg_excess:.1f}  尺寸 {bg.shape[1]}x{bg.shape[0]}")

    # 绿优势稍低的区域视为前景；高于 44 一律透明，压掉编码噪点带来的绿雾
    HI, LO = 44.0, 2.0

    os.makedirs(dst, exist_ok=True)
    for f in os.listdir(dst):
        if f.startswith("f") and f.endswith(".png"):
            os.remove(os.path.join(dst, f))

    stats = []
    for n, path in enumerate(files):
        obs = load_rgb(path)
        g_ex = obs[..., 1] - np.maximum(obs[..., 0], obs[..., 2])
        alpha = np.clip((HI - g_ex) / (HI - LO), 0.0, 1.0)
        alpha[alpha < 0.06] = 0.0

        # 棕色地面线 / 散落小点：暖色且相对中值背景几乎没变（静止元素）
        warm = (obs[..., 0] - obs[..., 2] > 20) & (obs[..., 0] < 210)
        static = np.max(np.abs(obs - bg), axis=2) < 18
        ground = ndimage.binary_dilation(warm & static, structure=S3, iterations=2)
        alpha[ground] = 0.0

        # 去掉孤立噪点，只保留有面积的连通域（猫主体、影子、尾巴等）
        core = alpha > 0.25
        lab, count = ndimage.label(core)
        if count:
            sizes = np.bincount(lab.ravel())
            sizes[0] = 0
            small = np.isin(lab, np.where(sizes < 120)[0])
            alpha[small] = 0.0

        # 反混合还原前景真实颜色，去掉绿幕反射造成的绿边
        a = np.maximum(alpha, 0.15)
        fg = (obs - (1.0 - alpha[..., None]) * bg) / a[..., None]
        fg = np.clip(fg, 0, 255)
        # 残余绿溢：绿色通道不得明显高于红蓝
        ceiling = np.maximum(fg[..., 0], fg[..., 2]) + 4.0
        fg[..., 1] = np.minimum(fg[..., 1], ceiling)
        fg = fg.astype(np.uint8)

        rgba = np.dstack([fg, np.round(alpha * 255).astype(np.uint8)])
        out = os.path.join(dst, f"f{n:03d}.png")
        Image.fromarray(rgba, "RGBA").save(out, optimize=True)
        stats.append(int((alpha > 0.25).sum()))
        if n % 40 == 0:
            print(f"  {n}/{len(files)}  前景像素 {stats[-1]}")

    print(f"完成: {len(stats)} 帧 -> {dst}")
    print(f"前景像素 min/中位/max = {min(stats)}/{int(np.median(stats))}/{max(stats)}")
    total = sum(os.path.getsize(os.path.join(dst, f"f{n:03d}.png")) for n in range(len(stats)))
    print(f"总大小 {total / 1e6:.1f} MB")

    # 验收预览：5 个时间点，深灰底 / 浅色底各一张
    picks = [0, 40, 120, 160, 200]
    tiles = []
    for i in picks:
        i = min(i, len(stats) - 1)
        im = Image.open(os.path.join(dst, f"f{i:03d}.png")).convert("RGBA")
        small = im.resize((480, 270))
        for color in [(45, 45, 48), (235, 235, 232)]:
            base = Image.new("RGB", small.size, color)
            base.paste(small, (0, 0), small)
            tiles.append(base)
    grid = Image.new("RGB", (960, 270 * len(picks)), "white")
    for k, tile in enumerate(tiles):
        grid.paste(tile, ((k % 2) * 480, (k // 2) * 270))
    grid.save("/tmp/wx_green_alpha_preview.png")
    print("预览图 /tmp/wx_green_alpha_preview.png")


if __name__ == "__main__":
    main()
