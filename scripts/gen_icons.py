#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成精致高对比度的深青/琥珀双色几何日报风格 PWA 图标：
- public/icons/icon-192.png
- public/icons/icon-512.png
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ICONS_DIR = PROJECT_ROOT / "public" / "icons"


def lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def render_master_icon(size: int = 1024) -> Image.Image:
    """在 1024x1024 高分辨率画布上绘制深青/琥珀几何日报图标（支持 4x 抗锯齿下采样）。"""
    img = Image.new("RGBA", (size, size), (10, 42, 46, 255))

    # 1. 满出血深青对角渐变背景（与 manifest theme_color #0F5C63 呼应，适配 maskable 任意裁切）
    bg_top_left = (10, 48, 52)     # #0A3034 深海青
    bg_bottom_right = (18, 96, 100) # #126064 翡翠深青
    px = img.load()
    for y in range(size):
        fy = y / (size - 1)
        for x in range(size):
            fx = x / (size - 1)
            t = 0.55 * fx + 0.45 * fy
            r, g, b = lerp_color(bg_top_left, bg_bottom_right, t)
            # 右上角加入柔和暖琥珀微光晕
            dx = (x - size * 0.78) / (size * 0.52)
            dy = (y - size * 0.22) / (size * 0.52)
            dist = math.hypot(dx, dy)
            if dist < 1.0:
                glow = (1.0 - dist) ** 2.2 * 0.22
                r = min(255, int(r + 245 * glow))
                g = min(255, int(g + 165 * glow))
                b = min(255, int(b + 35 * glow))
            px[x, y] = (r, g, b, 255)

    # 2. 用 alpha_composite 叠加极柔和的内层几何光环装饰线（安全区内，低对比不抢主体）
    ring_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ring_draw = ImageDraw.Draw(ring_layer, "RGBA")
    ring_pad = int(size * 0.085)
    ring_draw.rounded_rectangle(
        [ring_pad, ring_pad, size - ring_pad, size - ring_pad],
        radius=int(size * 0.19),
        outline=(255, 255, 255, 28),
        width=max(2, int(size * 0.005)),
    )
    img = Image.alpha_composite(img, ring_layer)

    draw = ImageDraw.Draw(img, "RGBA")

    # 3. 叠层折页阴影（后页深青半透明衬底，突出纸面层次）
    back_box = [
        int(size * 0.24),
        int(size * 0.25),
        int(size * 0.80),
        int(size * 0.81),
    ]
    draw.rounded_rectangle(
        back_box,
        radius=int(size * 0.075),
        fill=(6, 24, 27, 150),
    )

    # 后页琥珀侧边折页（右侧露出一道精炼暖琥珀色边条）
    fold_box = [
        int(size * 0.27),
        int(size * 0.23),
        int(size * 0.78),
        int(size * 0.77),
    ]
    draw.rounded_rectangle(
        fold_box,
        radius=int(size * 0.07),
        fill=(217, 119, 6, 255),  # #D97706 琥珀深金
    )

    # 4. 前景主简报卡片（温暖象牙白，极高对比度）
    card = [
        int(size * 0.19),
        int(size * 0.19),
        int(size * 0.73),
        int(size * 0.79),
    ]
    draw.rounded_rectangle(
        card,
        radius=int(size * 0.07),
        fill=(248, 250, 252, 255),  # #F8FAFC 象牙白
    )

    # 卡片内部报头：暖琥珀头条横幅
    header_bar = [
        int(size * 0.255),
        int(size * 0.265),
        int(size * 0.665),
        int(size * 0.355),
    ]
    draw.rounded_rectangle(
        header_bar,
        radius=int(size * 0.025),
        fill=(245, 158, 11, 255),  # #F59E0B 亮琥珀
    )
    # 报头内部高光细条（模拟报刊刊名排版）
    draw.rounded_rectangle(
        [
            int(size * 0.285),
            int(size * 0.298),
            int(size * 0.49),
            int(size * 0.322),
        ],
        radius=int(size * 0.012),
        fill=(255, 251, 235, 235),
    )

    # 卡片中段左栏：深青几何配图方块
    thumb = [
        int(size * 0.255),
        int(size * 0.405),
        int(size * 0.445),
        int(size * 0.585),
    ]
    draw.rounded_rectangle(
        thumb,
        radius=int(size * 0.028),
        fill=(15, 76, 75, 255),  # #0F4C4B 深青
    )
    # 配图方块内部极简几何山峰/数据折线亮纹
    draw.polygon(
        [
            (int(size * 0.275), int(size * 0.555)),
            (int(size * 0.335), int(size * 0.475)),
            (int(size * 0.380), int(size * 0.520)),
            (int(size * 0.425), int(size * 0.455)),
            (int(size * 0.425), int(size * 0.555)),
        ],
        fill=(251, 191, 36, 230),
    )

    # 卡片中段右栏：3 条精致排版摘要线
    line_color_dark = (15, 58, 60, 235)
    line_color_mid = (51, 102, 102, 185)
    right_lines = [
        (0.475, 0.415, 0.665, 0.447, line_color_dark),
        (0.475, 0.478, 0.640, 0.506, line_color_mid),
        (0.475, 0.538, 0.610, 0.566, line_color_mid),
    ]
    for x0, y0, x1, y1, col in right_lines:
        draw.rounded_rectangle(
            [int(size * x0), int(size * y0), int(size * x1), int(size * y1)],
            radius=int(size * 0.014),
            fill=col,
        )

    # 卡片下段：2 条通栏新闻行
    bottom_lines = [
        (0.255, 0.635, 0.665, 0.667, line_color_dark),
        (0.255, 0.698, 0.565, 0.728, line_color_mid),
    ]
    for x0, y0, x1, y1, col in bottom_lines:
        draw.rounded_rectangle(
            [int(size * x0), int(size * y0), int(size * x1), int(size * y1)],
            radius=int(size * 0.014),
            fill=col,
        )

    # 5. 右上角「双源共振」琥珀徽标（高辨识度焦点圆 + 双层共振脉冲弧）
    cx, cy = int(size * 0.74), int(size * 0.255)
    outer_r = int(size * 0.135)
    inner_r = int(size * 0.095)

    # 深青外描边隔离层（让徽标与白卡片边缘利落分离）
    draw.ellipse(
        [cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r],
        fill=(12, 49, 51, 255),
    )
    # 亮琥珀核心圆
    draw.ellipse(
        [cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r],
        fill=(251, 191, 36, 255),  # #FBBF24
    )
    # 中心象牙白星芒菱形（象征双源共振焦点）
    star_r = int(size * 0.052)
    star_in = int(size * 0.018)
    star_pts = [
        (cx, cy - star_r),
        (cx + star_in, cy - star_in),
        (cx + star_r, cy),
        (cx + star_in, cy + star_in),
        (cx, cy + star_r),
        (cx - star_in, cy + star_in),
        (cx - star_r, cy),
        (cx - star_in, cy - star_in),
    ]
    draw.polygon(star_pts, fill=(255, 255, 255, 255))

    return img


def generate_icons() -> list[Path]:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    master = render_master_icon(1024)
    outputs: list[Path] = []
    for dim in (192, 512):
        out_path = ICONS_DIR / f"icon-{dim}.png"
        resized = master.resize((dim, dim), Image.Resampling.LANCZOS)
        resized.save(out_path, format="PNG", optimize=True)
        outputs.append(out_path)
    return outputs


def main() -> int:
    paths = generate_icons()
    for p in paths:
        print(f"[OK] 已生成图标：{p} ({p.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
