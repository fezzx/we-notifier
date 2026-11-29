#!/usr/bin/env python3
"""把用户原视频抽出的帧序列，做成透明背景、无水印的桌宠 PNG 帧。

用法（需 numpy / scipy / Pillow，本机用 miniconda python3 运行）:

    swiftc -O shared/tools/extract_frames.swift -o /tmp/wx_extract_frames
    /tmp/wx_extract_frames "白色动漫猫桌面动画.mp4" /tmp/orig_seq
    python3 shared/tools/make_alpha_frames.py /tmp/orig_seq shared/assets/cat_alpha

原理: 原视频里浅灰底板、「豆包 AI 生成」白字、淡蓝 logo、右下播放按钮、
棕色地面线几乎完全静止，只有白猫在动。取多帧中值当背景板，逐帧差分后
静止元素全部归零；再用闭合描边 + 从四边洪泛把描边围住的猫身填实，
最后按暖棕色（地面线 R-B 约 29，猫描边为中性灰）剔除线头碎片，
输出带 alpha 的 PNG。这样水印不是「擦掉」，而是随背景一起变透明。
"""

import glob
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

S3 = np.ones((3, 3), dtype=bool)
S5 = np.ones((5, 5), dtype=bool)


def background(files):
    picks = [np.asarray(Image.open(files[i]).convert("RGB")).astype(np.int16)
             for i in range(0, len(files), 8)]
    return np.median(np.stack(picks), axis=0)


def foreground(a, bg):
    diff = np.abs(a - bg).max(axis=2)
    # 猫身是暖白 (R-B 比背景高约 7)，而飘动的「豆包 AI 生成」白字、
    # 淡蓝 logo、右下播放按钮都是中性亮白/偏蓝。中值背景板里没有这些
    # 飘动水印，逐帧差分会把它们当成前景，这里按颜色先剔掉。
    warm_excess = (a[..., 0] - a[..., 2]) - (bg[..., 0] - bg[..., 2])
    brightness = a.mean(axis=2) - bg.mean(axis=2)
    # 阈值只圈住真正的中性/偏冷水印像素；猫身边缘混合了背景，暖度会降到
    # 3~5，不能再按暖度误删，否则轮廓会变成锯齿。
    watermark = (a.mean(axis=2) > 222) & (warm_excess < 1)
    # 水印文字的暗色投影 / 压缩块比背景暗 6 以上，且亮度落在 205~233；
    # 深色描边（<205）和亮猫身（>233）都不动。
    mid_dark = (a.mean(axis=2) > 205) & (a.mean(axis=2) < 233) & (brightness < -6)
    cand = ndimage.binary_opening((diff > 14) & ~watermark & ~mid_dark, structure=S3)

    # 描边抗锯齿处补一圈深色像素，让手绘线条闭合成环
    near = ndimage.binary_dilation(cand, structure=S3, iterations=4)
    dark = (a.mean(axis=2) < 205) & near & ~mid_dark
    ring = cand | dark
    barrier = ndimage.binary_dilation(
        ndimage.binary_closing(ring, structure=S5, iterations=2), structure=S3)

    passable = ~barrier
    seed = np.zeros(cand.shape, dtype=bool)
    seed[0, :] = passable[0, :]
    seed[-1, :] = passable[-1, :]
    seed[:, 0] |= passable[:, 0]
    seed[:, -1] |= passable[:, -1]
    outside = ndimage.binary_propagation(seed, mask=passable, structure=S3)

    base = (~outside) | ring
    holes = ndimage.binary_fill_holes(base) & ~base
    # 只回填「像猫」的洞：猫身是暖白 (R-B≈10)、描边是深色。
    # 水印白字 / 浅灰底板 (R-B≈0) 留在洞里保持透明，否则闭合描边会把
    # 「豆包 AI 生成」的笔画连同底板一起填成白色方块。
    # 水印文字的暗色描边比背景暗约 10，猫身则与背景等亮或更亮
    brightness = a.mean(axis=2) - bg.mean(axis=2)
    like_cat = ((warm_excess >= 3) & (brightness > -9)) | (a.mean(axis=2) < 180)
    fg = ndimage.binary_closing(base | (holes & like_cat), structure=S3, iterations=1)

    # 地面线是暖棕色，猫的描边/影子是中性灰
    warm = ((a[..., 0] - a[..., 2]) > 12) & (a.mean(axis=2) < 215)
    fg &= ~ndimage.binary_dilation(warm, structure=S3)

    # 只保留猫主体及其附近的碎片，丢掉细长水平线段和孤立噪点
    lab, n = ndimage.label(fg)
    slices = ndimage.find_objects(lab)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    main = int(sizes.argmax())
    ms = slices[main - 1]
    mx0, mx1 = ms[1].start, ms[1].stop
    my0, my1 = ms[0].start, ms[0].stop
    keep = np.zeros_like(fg)
    for k in range(1, n + 1):
        sl = slices[k - 1]
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if sizes[k] < 200:
            continue
        if k != main and h < 9 and w > 3 * h:
            continue
        if k != main:
            cx, cy = (sl[1].start + sl[1].stop) / 2, (sl[0].start + sl[0].stop) / 2
            if not (mx0 - 40 <= cx <= mx1 + 40 and my0 - 40 <= cy <= my1 + 50):
                continue
        keep |= (lab == k)

    # 只补 1px 缺口，不用中值滤波：手绘描边只有 1~2px 宽，
    # 中值滤波会把连续描边削成断续虚线。
    keep = ndimage.binary_closing(keep, structure=S3, iterations=1)
    # 补掉猫身上的小破洞（水印被剔除后留下的针孔），但保留腿间等大空隙
    holes = ndimage.binary_fill_holes(keep) & ~keep
    lab_h, nh = ndimage.label(holes)
    sizes_h = np.bincount(lab_h.ravel())
    sizes_h[0] = 0
    small = [k for k in range(1, nh + 1) if sizes_h[k] <= 150]
    if small:
        keep |= np.isin(lab_h, small)
    return keep


def main():
    src, dst = sys.argv[1], sys.argv[2]
    os.makedirs(dst, exist_ok=True)
    files = sorted(glob.glob(os.path.join(src, "f*.png")))
    if len(files) < 100:
        sys.exit(f"帧数不足: {len(files)}")
    bg = background(files)
    areas = []
    for path in files:
        a = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
        fg = foreground(a, bg)
        areas.append(int(fg.sum()))
        # 距离变换羽化：只在轮廓 ±1px 内做渐变，细描边内部依旧全不透明。
        # 直接对二值图高斯模糊会削断 1~2px 的手绘线条，变成虚线。
        inside = ndimage.distance_transform_edt(fg)
        outside = ndimage.distance_transform_edt(~fg)
        signed = inside - outside
        alpha = np.clip((signed + 0.9) / 1.8 * 255, 0, 255)
        alpha = ndimage.gaussian_filter(alpha, 0.35).astype(np.uint8)
        rgba = np.dstack([np.clip(a, 0, 255).astype(np.uint8), alpha])
        out = os.path.join(dst, os.path.basename(path))
        Image.fromarray(rgba, "RGBA").save(out, optimize=True)
        if len(areas) % 40 == 0:
            print(f"  {len(areas)}/{len(files)} 帧")
    print(f"==> {len(areas)} 帧 -> {dst}")
    print(f"    前景像素 min={min(areas)} max={max(areas)} avg={sum(areas)//len(areas)}")
    small = [i for i, v in enumerate(areas) if v < 700]
    print(f"    疑似空帧/边缘帧: {len(small)} {small[:15]}")

    # 验收预览：深灰与浅色两种底，确认透明与无水印
    picks = [0, 40, 120, 160, 200]
    tiles = []
    for i in picks:
        im = Image.open(os.path.join(dst, f"f{i:03d}.png")).convert("RGBA")
        for color in [(45, 45, 48), (236, 236, 233)]:
            base = Image.new("RGB", im.size, color)
            base.paste(im, (0, 0), im)
            tiles.append(base.resize((480, 270)))
    grid = Image.new("RGB", (960, 270 * len(picks)), "white")
    for k, tile in enumerate(tiles):
        grid.paste(tile, ((k % 2) * 480, (k // 2) * 270))
    grid.save("/tmp/wx_alpha_final_preview.png")
    print("    预览: /tmp/wx_alpha_final_preview.png")


if __name__ == "__main__":
    main()
