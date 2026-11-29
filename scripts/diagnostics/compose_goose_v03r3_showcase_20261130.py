"""Compose the V0.3R3 GitHub preview from verified native CAD renders:
1. goose_v03r3_brooding_triptych.png    (3000 x 1060) — Solved motion progression
2. goose_v03r3_four_colorways_squad.png (3200 x 1020) — 4-Colorway Studio Lineup
3. goose_v03r3_flagship_poster.png      (3840 x 2160) — 4K UHD One-Glance Technical Poster

The studio poses and numeric diagnostics come from the same frozen R3 source.
Training and EVT remain held in the source receipts.
Usage:
  .venv/bin/python scripts/diagnostics/compose_goose_v03r3_showcase_20261130.py --render-dir <render-folder> --handoff <b-release-folder>
"""
from __future__ import annotations

import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
ROBOT = ROOT / "robots/goose_v0_2"
IMG_DIR = ROBOT / "images/v03r3_20261130"
EVIDENCE_DIR = ROBOT / "evidence/v03r3_20261130"
THEMES = ("sky", "graphite", "cream", "lavender")
POSES = ("standing", "single_foot_lifted", "brooding_197mm")

# Editorial Light-Studio + Dark-Masthead Palette (harmonized with V0.2 005)
C_CANVAS = (246, 245, 241)       # #F6F5F1 warm gallery alabaster
C_CARD = (255, 255, 255)         # #FFFFFF
C_BORDER = (224, 222, 214)       # #E0DED6 crisp warm hairline
C_DARK = (20, 25, 35)            # #141923 Braun/studio slate
C_PILL = (31, 39, 53)            # #1F2735 masthead pill
C_PILL_LINE = (58, 70, 92)       # #3A465C
C_INK = (22, 27, 36)             # #161B24
C_MUTED = (92, 102, 118)         # #5C6676
C_SUBTLE_BG = (249, 249, 247)    # #F9F9F7
C_ROW_ALT = (247, 248, 251)      # #F7F8FB
C_ORANGE = (255, 106, 19)        # #FF6A13 Goose signature tangerine
C_AMBER = (245, 180, 24)         # #F5B418 warm gold
C_CREAM = (242, 229, 207)        # #F2E5CF warm cream
C_PASS_BG = (226, 246, 234)      # #E2F6EA
C_PASS_FG = (15, 115, 62)        # #0F733E
C_HOLD_BG = (254, 242, 224)      # #FEF2E0
C_HOLD_FG = (180, 83, 9)         # #B45309


def font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    """Load crisp system NotoSans / DejaVuSansMono fonts."""
    if mono:
        paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
    else:
        paths = [
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def crop_studio(path: Path, box_norm: tuple[float, float, float, float]) -> Image.Image:
    """Crop a studio 1600x1600 render using normalized (x0, y0, x1, y1) coordinates."""
    im = Image.open(path).convert("RGB")
    w, h = im.size
    x0, y0, x1, y1 = box_norm
    return im.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))


def paste_studio_fit(
    canvas: Image.Image,
    src: Image.Image,
    box: tuple[int, int, int, int],
    radius: int = 12,
    border: tuple[int, int, int] | None = (224, 222, 214),
) -> None:
    """Contain-fit full head-to-toe src inside box and seamlessly extend studio cyclorama edges."""
    x0, y0, x1, y1 = box
    tw, th = x1 - x0, y1 - y0
    sw, sh = src.size
    scale = min(tw / sw, th / sh)
    nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
    rs = np.asarray(src.convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS), dtype=np.uint8)

    # Start with seamless backdrop tiled from left/right clean cyclorama scanline columns
    panel = np.empty((th, tw, 3), dtype=np.uint8)
    px = (tw - nw) // 2
    py = (th - nh) // 2

    # Build vertical full-height column profile from source left/right border medians
    src_y_map = np.clip(np.round((np.arange(th) - py) * (sh / max(1, nh))).astype(int), 0, sh - 1)
    src_arr = np.asarray(src.convert("RGB"), dtype=np.uint8)
    left_strip = src_arr[src_y_map, :8, :].mean(axis=1).astype(np.uint8)   # (th, 3)
    right_strip = src_arr[src_y_map, -8:, :].mean(axis=1).astype(np.uint8) # (th, 3)

    if px > 0:
        panel[:, :px, :] = left_strip[:, None, :]
    if px + nw < tw:
        panel[:, px + nw:, :] = right_strip[:, None, :]

    # If th > nh, extend top & bottom cyclorama smoothly from top/bottom rows
    full_band = np.empty((th, nw, 3), dtype=np.uint8)
    if py > 0:
        full_band[:py, :, :] = rs[0:1, :, :]
    full_band[py:py + nh, :, :] = rs
    if py + nh < th:
        full_band[py + nh:, :, :] = rs[-1:, :, :]
    panel[:, px:px + nw, :] = full_band

    panel_im = Image.fromarray(panel, mode="RGB")
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, tw - 1, th - 1], radius=radius, fill=255)
    canvas.paste(panel_im, (x0, y0), mask)
    if border is not None:
        ImageDraw.Draw(canvas).rounded_rectangle([x0, y0, x1 - 1, y1 - 1], radius=radius, outline=border, width=2)


def draw_badge(
    draw: ImageDraw.ImageDraw,
    pos: tuple[int, int],
    text: str,
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    fnt: ImageFont.FreeTypeFont,
    pad_x: int = 12,
    pad_y: int = 5,
    right_align: bool = False,
) -> int:
    """Draw a sleek status pill; returns width."""
    bb = draw.textbbox((0, 0), text, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + pad_x * 2, th + pad_y * 2 + 2
    x = pos[0] - pw if right_align else pos[0]
    y = pos[1]
    draw.rounded_rectangle([x, y, x + pw, y + ph], radius=ph // 2, fill=bg)
    draw.text((x + pad_x, y + pad_y - 1), text, font=fnt, fill=fg)
    return pw


def draw_card_frame(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    right_tag: str = "",
    accent: tuple[int, int, int] = C_ORANGE,
    hdr_h: int = 48,
) -> int:
    """Draw a clean editorial card with crisp dark header and thin accent rule."""
    x0, y0, x1, y1 = box
    draw.rounded_rectangle([x0, y0, x1, y1], radius=16, fill=C_CARD, outline=C_BORDER, width=2)
    draw.rounded_rectangle([x0, y0, x1, y0 + hdr_h], radius=16, fill=C_DARK)
    draw.rectangle([x0, y0 + hdr_h // 2, x1, y0 + hdr_h], fill=C_DARK)
    draw.rectangle([x0, y0 + hdr_h - 3, x1, y0 + hdr_h], fill=accent)
    draw.rectangle([x0 + 18, y0 + 13, x0 + 24, y0 + hdr_h - 14], fill=accent)
    draw.text((x0 + 36, y0 + (hdr_h - 24) // 2 - 2), title, font=font(21, bold=True), fill=(255, 255, 255))
    if right_tag:
        f_tag = font(15, bold=True, mono=True)
        bb = draw.textbbox((0, 0), right_tag, font=f_tag)
        draw.text((x1 - 20 - (bb[2] - bb[0]), y0 + (hdr_h - 18) // 2 - 1), right_tag, font=f_tag, fill=(195, 206, 224))
    return y0 + hdr_h + 14


def compose_brooding_triptych() -> Path:
    """3000 x 1060 widescreen solved motion progression in Warm Cream (100% head-to-toe)."""
    W, H = 3000, 1060
    im = Image.new("RGB", (W, H), C_CANVAS)
    d = ImageDraw.Draw(im)

    d.rectangle([0, 0, W, 94], fill=C_DARK)
    d.rectangle([0, 90, W, 94], fill=C_ORANGE)
    d.text((38, 22), "GOOSE V0.3R3  ·  STUDIO MOTION STUDY (WARM CREAM)", font=font(30, bold=True), fill=(255, 255, 255))
    draw_badge(d, (W - 36, 28), "280 mm STANCE  ·  16.348 kg  ·  197.0 mm FLAT-FOOT Z-FOLD", C_PILL, C_CREAM, font(18, bold=True, mono=True), right_align=True)

    # Identical framing across all 3 poses preserves exact physical -197 mm vertical drop on screen
    same_cam = (0.06, 0.04, 0.94, 0.96)
    cards = [
        ("01 · STANDING", "Measured return-to-stand frame", IMG_DIR / "goose_v03r3_theme_cream.png", "CPU FRAME"),
        ("02 · SINGLE-FOOT SUPPORT", "+54.0 mm Whole-Shoe Clearance", IMG_DIR / "goose_v03r3_single_foot_cream_front34.png", "GB10 FRAME"),
        ("03 · FLAT-FOOT Z-FOLD BROODING", "197.001 mm · Held on all four sole zones", IMG_DIR / "goose_v03r3_brooding_cream_front34.png", "CPU FRAME"),
    ]
    pad_x, gap, y0, card_h = 36, 26, 118, 906
    cw = (W - 2 * pad_x - 2 * gap) // 3
    for idx, (title, sub, pth, tag) in enumerate(cards):
        cx0 = pad_x + idx * (cw + gap)
        cx1 = cx0 + cw
        cy1 = y0 + card_h
        d.rounded_rectangle([cx0, y0, cx1, cy1], radius=18, fill=C_CARD, outline=C_BORDER, width=2)
        src = crop_studio(pth, same_cam)
        paste_studio_fit(im, src, (cx0 + 14, y0 + 14, cx1 - 14, cy1 - 92), radius=12, border=(222, 224, 228))
        # On Card 3, put crisp Rear 3/4 inset in upper-left sky area where brooding leaves clean room
        if idx == 2:
            inset_src = crop_studio(IMG_DIR / "goose_v03r3_brooding_cream_rear34.png", (0.14, 0.22, 0.86, 0.95))
            in_box = (cx0 + 28, y0 + 28, cx0 + 318, y0 + 278)
            paste_studio_fit(im, inset_src, in_box, radius=12, border=(255, 255, 255))
            d.rounded_rectangle([in_box[0] + 10, in_box[1] + 10, in_box[0] + 136, in_box[1] + 34], radius=6, fill=(20, 25, 35))
            d.text((in_box[0] + 18, in_box[1] + 12), "R3 REAR 3/4", font=font(13, bold=True), fill=(255, 255, 255))
        d.text((cx0 + 22, cy1 - 74), title, font=font(23, bold=True), fill=C_INK)
        d.text((cx0 + 22, cy1 - 42), sub, font=font(17), fill=C_MUTED)
        draw_badge(d, (cx1 - 20, cy1 - 66), tag, C_PASS_BG, C_PASS_FG, font(16, bold=True), right_align=True)

    out = IMG_DIR / "goose_v03r3_brooding_triptych.png"
    im.save(out, optimize=True)
    return out


def compose_four_colorways_squad() -> Path:
    """3200 x 1040 MicroDuck-style 4-colorway lineup banner (100% head-to-toe)."""
    W, H = 3200, 1040
    im = Image.new("RGB", (W, H), C_CANVAS)
    d = ImageDraw.Draw(im)

    d.rectangle([0, 0, W, 94], fill=C_DARK)
    d.rectangle([0, 90, W, 94], fill=C_AMBER)
    d.text((38, 22), "GOOSE V0.3R3  ·  MICRODUCK-INSPIRED STUDIO COLORWAYS", font=font(29, bold=True), fill=(255, 255, 255))
    draw_badge(d, (W - 36, 28), "72 VERIFIED 1600px RENDERS  ·  FROZEN R3 GEOMETRY", C_PILL, C_CREAM, font(17, bold=True, mono=True), right_align=True)

    schemes = [
        ("Sky", "Cyan · Tangerine · Gold", IMG_DIR / "goose_v03r3_theme_sky.png", [(107, 196, 232), (255, 106, 19), (255, 184, 28)]),
        ("Graphite", "Charcoal · Purple · Canary", IMG_DIR / "goose_v03r3_theme_graphite.png", [(69, 73, 82), (245, 199, 36), (132, 94, 194)]),
        ("Warm Cream · Flagship", "Ivory · Tangerine · Amber", IMG_DIR / "goose_v03r3_theme_cream.png", [(242, 229, 207), (255, 106, 19), (255, 195, 43)]),
        ("Lavender", "Soft Lilac · Canary · Cyan", IMG_DIR / "goose_v03r3_theme_lavender.png", [(182, 156, 226), (245, 199, 36), (85, 196, 232)]),
    ]
    pad_x, gap, y0, ch = 36, 22, 118, 888
    cw = (W - 2 * pad_x - 3 * gap) // 4
    crop_box = (0.06, 0.04, 0.94, 0.96)
    for i, (name, sub, pth, dots) in enumerate(schemes):
        cx0 = pad_x + i * (cw + gap)
        cx1 = cx0 + cw
        cy1 = y0 + ch
        is_flag = "Flagship" in name
        d.rounded_rectangle([cx0, y0, cx1, cy1], radius=16, fill=C_CARD, outline=C_ORANGE if is_flag else C_BORDER, width=3 if is_flag else 2)
        paste_studio_fit(im, crop_studio(pth, crop_box), (cx0 + 12, y0 + 12, cx1 - 12, cy1 - 90), radius=12, border=(224, 226, 230))
        d.text((cx0 + 20, cy1 - 74), name, font=font(24, bold=True), fill=C_INK)
        d.text((cx0 + 20, cy1 - 42), sub, font=font(15), fill=C_MUTED)
        sx = cx1 - 24
        for col in reversed(dots):
            d.ellipse([sx - 20, cy1 - 68, sx, cy1 - 48], fill=col, outline=(180, 184, 192), width=1)
            sx -= 28

    out = IMG_DIR / "goose_v03r3_four_colorways_squad.png"
    im.save(out, optimize=True)
    return out


def compose_flagship_poster() -> Path:
    """3840 x 2160 4K UHD One-Glance Technical Poster for Goose V0.3R3 (100% head-to-toe framing)."""
    W, H = 3840, 2160
    im = Image.new("RGB", (W, H), C_CANVAS)
    d = ImageDraw.Draw(im)

    # ── TOP MASTHEAD ──────────────────────────────────────────────────────────
    HDR_H = 164
    d.rectangle([0, 0, W, HDR_H], fill=C_DARK)
    d.rectangle([0, 0, 12, HDR_H], fill=C_AMBER)
    d.rectangle([0, HDR_H - 5, W, HDR_H], fill=C_ORANGE)

    draw_badge(d, (46, 20), "DIGITAL PROTOTYPE PREVIEW  ·  TRAINING ADMISSION HELD", C_ORANGE, (255, 255, 255), font(16, bold=True), pad_x=14, pad_y=4)
    d.text((46, 56), "Goose V0.3R3", font=font(48, bold=True), fill=(255, 255, 255))
    d.text((388, 72), "Interactive Long-Neck Biped  ·  280 mm Stance  ·  197 mm Flat-Foot Brooding  ·  SaiLab 3.15.0 / GB10", font=font(22), fill=(208, 218, 234))

    kpis = [
        ("16.35 kg", "21-BODY NOMINAL MASS", C_CREAM, C_AMBER),
        ("280 mm", "HIP STANCE", C_CREAM, C_ORANGE),
        ("197.0 mm", "FLAT-FOOT BROODING", (167, 243, 208), (16, 185, 129)),
        ("329.7 sps", "GB10 32-ENV THROUGHPUT", (186, 230, 253), (56, 189, 248)),
        ("EVT Hold", "KNEE CHEEK STIFFENING", (253, 230, 138), (245, 158, 11)),
    ]
    kw, kgap = 224, 14
    kx = W - 44 - (5 * kw + 4 * kgap)
    for val, lbl, vcol, top_bar in kpis:
        d.rounded_rectangle([kx, 26, kx + kw, 134], radius=12, fill=C_PILL, outline=C_PILL_LINE, width=1)
        d.rectangle([kx + 18, 38, kx + kw - 18, 42], fill=top_bar)
        bbv = d.textbbox((0, 0), val, font=font(30, bold=True))
        bbl = d.textbbox((0, 0), lbl, font=font(13, bold=True))
        d.text((kx + (kw - (bbv[2] - bbv[0])) // 2, 52), val, font=font(30, bold=True), fill=vcol)
        d.text((kx + (kw - (bbl[2] - bbl[0])) // 2, 100), lbl, font=font(13, bold=True), fill=(176, 190, 212))
        kx += kw + kgap

    # ── LAYOUT GRID ───────────────────────────────────────────────────────────
    PAD = 38
    GAP = 22
    Y0 = HDR_H + 24
    Y1 = H - 34
    LEFT_W = 1320
    RX0 = PAD + LEFT_W + GAP
    RX1 = W - PAD

    # ── LEFT COLUMN: WARM CREAM FLAGSHIP HERO & BROODING DUO ──────────────────
    cy = draw_card_frame(d, (PAD, Y0, PAD + LEFT_W, Y1), "Warm Cream · Standing Preview", "NATIVE CAD · EEVEE STUDIO", C_ORANGE, hdr_h=50)
    hero_src = crop_studio(IMG_DIR / "goose_v03r3_hero_cream.png", (0.10, 0.04, 0.90, 0.95))
    hero_box = (PAD + 18, cy, PAD + LEFT_W - 18, cy + 1235)
    paste_studio_fit(im, hero_src, hero_box, radius=14)
    sub_y0 = hero_box[3] + 16
    sub_y1 = Y1 - 114
    half_w = (LEFT_W - 36 - 16) // 2
    b1_box = (PAD + 18, sub_y0, PAD + 18 + half_w, sub_y1)
    b2_box = (PAD + 18 + half_w + 16, sub_y0, PAD + LEFT_W - 18, sub_y1)
    # Use clean headroom crop specifically for sitting brooding frames so badge never kisses the head!
    paste_studio_fit(im, crop_studio(IMG_DIR / "goose_v03r3_brooding_cream_front34.png", (0.10, 0.14, 0.90, 0.96)), b1_box, radius=12)
    paste_studio_fit(im, crop_studio(IMG_DIR / "goose_v03r3_brooding_cream_rear34.png", (0.10, 0.14, 0.90, 0.96)), b2_box, radius=12)
    d.rounded_rectangle([b1_box[0] + 10, b1_box[1] + 10, b1_box[0] + 292, b1_box[1] + 38], radius=7, fill=(20, 25, 35))
    d.text((b1_box[0] + 20, b1_box[1] + 14), "197.0 mm BROODING · FRONT 3/4", font=font(14, bold=True), fill=(255, 255, 255))
    d.rounded_rectangle([b2_box[0] + 10, b2_box[1] + 10, b2_box[0] + 284, b2_box[1] + 38], radius=7, fill=(20, 25, 35))
    d.text((b2_box[0] + 20, b2_box[1] + 14), "197.0 mm BROODING · REAR 3/4", font=font(14, bold=True), fill=(255, 255, 255))

    fy0 = Y1 - 96
    d.rounded_rectangle([PAD + 18, fy0, PAD + LEFT_W - 18, Y1 - 16], radius=10, fill=C_SUBTLE_BG, outline=C_BORDER, width=1)
    d.text((PAD + 34, fy0 + 13), "Frozen R3 Prototype  ·  953 Native Occurrences  ·  1,659 Cold-Reopen Solids", font=font(17, bold=True), fill=C_INK)
    d.text((PAD + 34, fy0 + 44), "STEP: 282c6c1d  |  Register: 79138fa7  |  MCI: 78968bdf  |  Original shoe geometry · 005 finish palette", font=font(14, mono=True), fill=C_MUTED)

    # ── RIGHT BAND 1: SOLVED KINEMATICS STRIP ─────────────────────────────────
    R1_Y1 = Y0 + 610
    ry1 = draw_card_frame(d, (RX0, Y0, RX1, R1_Y1), "01 · Source-Bound Motion Frames", "MUJOCO / MJWARP 3.15.0", C_ORANGE, hdr_h=48)
    rw = RX1 - RX0 - 36
    tw = (rw - 3 * 16) // 4
    poses = [
        ("Standing", "Return-to-stand frame", IMG_DIR / "goose_v03r3_theme_cream.png", (0.06, 0.04, 0.94, 0.96), "REFERENCE"),
        ("Single-Foot Support", "+54.0 mm Lift · Sustained Hold", IMG_DIR / "goose_v03r3_single_foot_cream_front34.png", (0.06, 0.04, 0.94, 0.96), "GB10 8/8"),
        ("Flat-Foot Brooding (Front)", "197.001 mm in the 400-step hold", IMG_DIR / "goose_v03r3_brooding_cream_front34.png", (0.06, 0.04, 0.94, 0.96), "CPU/GB10 4/4"),
        ("Brooding · Rear 3/4", "Original shoes · two soles flat", IMG_DIR / "goose_v03r3_brooding_cream_rear34.png", (0.06, 0.04, 0.94, 0.96), "CPU FRAME"),
    ]
    for i, (pt, ps, pp, cr, ptag) in enumerate(poses):
        tx0 = RX0 + 18 + i * (tw + 16)
        tx1 = tx0 + tw
        paste_studio_fit(im, crop_studio(pp, cr), (tx0, ry1, tx1, R1_Y1 - 74), radius=12)
        d.text((tx0 + 6, R1_Y1 - 64), pt, font=font(18, bold=True), fill=C_INK)
        d.text((tx0 + 6, R1_Y1 - 38), ps, font=font(14), fill=C_MUTED)
        draw_badge(d, (tx1 - 4, R1_Y1 - 66), ptag, C_PASS_BG, C_PASS_FG, font(13, bold=True), pad_x=10, pad_y=4, right_align=True)

    # ── RIGHT BAND 2: 4-COLORWAY STUDIO LINEUP ────────────────────────────────
    R2_Y0 = R1_Y1 + GAP
    R2_Y1 = R2_Y0 + 604
    ry2 = draw_card_frame(d, (RX0, R2_Y0, RX1, R2_Y1), "02 · MicroDuck-Style 4-Colorway Theme Suite", "72 VERIFIED 1600px PNGs", C_AMBER, hdr_h=48)
    cols = [
        ("Sky", "#6BC4E8 · Tangerine · Gold", IMG_DIR / "goose_v03r3_theme_sky.png", [(107, 196, 232), (255, 106, 19), (255, 184, 28)]),
        ("Graphite", "#454952 · Canary · Purple", IMG_DIR / "goose_v03r3_theme_graphite.png", [(69, 73, 82), (245, 199, 36), (132, 94, 194)]),
        ("Warm Cream (Flagship)", "#F2E5CF · Tangerine · Amber", IMG_DIR / "goose_v03r3_theme_cream.png", [(242, 229, 207), (255, 106, 19), (255, 195, 43)]),
        ("Lavender", "#B69CE2 · Canary · Cyan", IMG_DIR / "goose_v03r3_theme_lavender.png", [(182, 156, 226), (245, 199, 36), (85, 196, 232)]),
    ]
    for i, (cn, cs, cp, cdots) in enumerate(cols):
        tx0 = RX0 + 18 + i * (tw + 16)
        tx1 = tx0 + tw
        paste_studio_fit(im, crop_studio(cp, (0.06, 0.04, 0.94, 0.96)), (tx0, ry2, tx1, R2_Y1 - 74), radius=12)
        d.text((tx0 + 6, R2_Y1 - 64), cn, font=font(18, bold=True), fill=C_INK)
        d.text((tx0 + 6, R2_Y1 - 38), cs, font=font(14), fill=C_MUTED)
        sx = tx1 - 6
        for cdot in reversed(cdots):
            d.ellipse([sx - 18, R2_Y1 - 64, sx, R2_Y1 - 46], fill=cdot, outline=(170, 174, 182), width=1)
            sx -= 24

    # ── RIGHT BAND 3: THREE ENGINEERING SCORECARD CARDS ───────────────────────
    R3_Y0 = R2_Y1 + GAP
    cw3 = ((RX1 - RX0) - 2 * GAP) // 3
    box_a = (RX0, R3_Y0, RX0 + cw3, Y1)
    box_b = (RX0 + cw3 + GAP, R3_Y0, RX0 + 2 * cw3 + GAP, Y1)
    box_c = (RX0 + 2 * (cw3 + GAP), R3_Y0, RX1, Y1)

    ya = draw_card_frame(d, box_a, "03 · Architecture & Hardware Stack", "21 BODIES", C_ORANGE, hdr_h=48)
    rows_a = [
        ("Stance / Active DOF", "280 mm  ·  18 Active DOF + 2 Passive Beak", "FROZEN", C_PASS_BG, C_PASS_FG),
        ("Mass (Nom / Heavy)", "16.348 kg / 16.748 kg  (-2.42 kg vs 005)", "MCI CALC", C_PASS_BG, C_PASS_FG),
        ("Cold-Reopen Native CAD", "953 Occurrences · 1,659 Valid Solids", "PASS", C_PASS_BG, C_PASS_FG),
        ("Hip & Knee Actuators", "DM-J4340P hip roll, hip pitch and knee pitch", "CAD", C_ROW_ALT, C_MUTED),
        ("Ankle Split-Axis + Shoes", "005 AK45-36/10 · ±25° Stops · Original Shoes", "005 SRC", C_PASS_BG, C_PASS_FG),
        ("12S P28A Power Layout", "10+2 split pack · TinyBMS · Protect+ assembly", "CAD", C_ROW_ALT, C_MUTED),
        ("Cross-Knee Fastener Clearance", "0.025696 mm³ per side at near extension", "HOLD", C_HOLD_BG, C_HOLD_FG),
    ]
    ry = ya + 2
    for idx, (k, v, st, bg, fg) in enumerate(rows_a):
        rbox = (box_a[0] + 16, ry, box_a[2] - 16, ry + 78)
        d.rounded_rectangle(rbox, radius=8, fill=C_ROW_ALT if idx % 2 == 0 else C_CARD, outline=(235, 236, 240), width=1)
        d.text((rbox[0] + 12, ry + 10), k, font=font(17, bold=True), fill=C_INK)
        d.text((rbox[0] + 12, ry + 39), v, font=font(15), fill=C_MUTED)
        draw_badge(d, (rbox[2] - 10, ry + 18), st, bg, fg, font(13, bold=True), pad_x=10, pad_y=4, right_align=True)
        ry += 85

    yb = draw_card_frame(d, box_b, "04 · SaiLab 3.15.0 & GB10 Matrix", "MUJOCO / MJWARP", (2, 132, 199), hdr_h=48)
    rows_b = [
        ("197 mm Flat-Foot Brooding", "CPU 4/4 & GB10 4/4 · 400/400 Steps + Rise", "4/4 + 4/4", C_PASS_BG, C_PASS_FG),
        ("Single-Foot Lift (+54.0 mm)", "GB10 8/8 (+10mm) · CPU 6/8 (+8mm) / 4/8 (+10mm)", "GB10 8/8", C_PASS_BG, C_PASS_FG),
        ("CPU Return-to-Stand Drift", "Four light cases reached 15.63–16.18 mm (>15 mm)", "HOLD", C_HOLD_BG, C_HOLD_FG),
        ("Beak Grasp & ±38 N Tow", "24/24 (100/500 g) · 2/2 static tow preposes", "NUMERIC", C_PASS_BG, C_PASS_FG),
        ("32-Env GPU Throughput", "GB10 1,536 Timed Substeps · 329.7 world-steps/s", "329.7 sps", C_PASS_BG, C_PASS_FG),
        ("3-Process PPO Resume", "Exact Bitwise Match on CPU & GB10 Restarts", "BIT-EXACT", C_PASS_BG, C_PASS_FG),
        ("70° Side-Fall Discrete Proxy", "70° side-fall proxy boundary recorded", "LIMITATION", C_HOLD_BG, C_HOLD_FG),
    ]
    ry = yb + 2
    for idx, (k, v, st, bg, fg) in enumerate(rows_b):
        rbox = (box_b[0] + 16, ry, box_b[2] - 16, ry + 78)
        d.rounded_rectangle(rbox, radius=8, fill=C_ROW_ALT if idx % 2 == 0 else C_CARD, outline=(235, 236, 240), width=1)
        d.text((rbox[0] + 12, ry + 10), k, font=font(17, bold=True), fill=C_INK)
        d.text((rbox[0] + 12, ry + 39), v, font=font(15), fill=C_MUTED)
        draw_badge(d, (rbox[2] - 10, ry + 18), st, bg, fg, font(13, bold=True), pad_x=10, pad_y=4, right_align=True)
        ry += 85

    yc = draw_card_frame(d, box_c, "05 · Prototype Status & EVT Hold", "CURRENT REVISION", (180, 83, 9), hdr_h=48)
    d_box = (box_c[0] + 16, yc + 2, box_c[2] - 16, yc + 244)
    d.rounded_rectangle(d_box, radius=12, fill=(250, 245, 235), outline=(239, 210, 162), width=2)
    draw_badge(d, (d_box[0] + 14, d_box[1] + 12), "SAILAB TRAINING ADMISSION HELD", C_HOLD_FG, (255, 255, 255), font(14, bold=True), pad_x=12, pad_y=4)
    dig_lines = [
        "• CPU second-round return-to-stand drift exceeds 15 mm.",
        "• Native cross-knee fastener contact recurs in the motion traces.",
        "• The visible ankle XT30 leads await upstream termination.",
        "• The published images show the frozen digital prototype.",
    ]
    ly = d_box[1] + 54
    for ln in dig_lines:
        d.text((d_box[0] + 16, ly), ln, font=font(16), fill=(91, 54, 16))
        ly += 44

    h_box = (box_c[0] + 16, yc + 258, box_c[2] - 16, Y1 - 16)
    d.rounded_rectangle(h_box, radius=12, fill=(254, 246, 232), outline=(245, 198, 128), width=2)
    draw_badge(d, (h_box[0] + 14, h_box[1] + 12), "HARDWARE FABRICATION · EVT HOLD", C_HOLD_FG, (255, 255, 255), font(14, bold=True), pad_x=12, pad_y=4)
    hold_lines = [
        "1. Knee C45 Steel Cheek Hotspot at (-11.27, -189.87, 187.04) mm:",
        "   416.16 N flat-landing deflects 23.23 mm (568.4 MPa; 1,116.3 MPa",
        "   factored drive). Resolve local yielding and loaded clearance.",
        "2. Resolve screw-head clearance and the M2×6 / 12 mm mismatch.",
        "3. Close XT30 termination and strain relief; recheck HP #04.",
        "4. Complete EVT bench checklist: 35°C thermal soak, fault & hip load.",
    ]
    ly = h_box[1] + 56
    for idx_h, ln in enumerate(hold_lines):
        is_main = ln[0].isdigit()
        d.text((h_box[0] + 16, ly), ln, font=font(16, bold=is_main), fill=(110, 48, 8) if is_main else (90, 52, 20))
        ly += 42 if idx_h != 2 else 48

    out = IMG_DIR / "goose_v03r3_flagship_poster.png"
    im.save(out, optimize=True)
    return out


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def sha(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify_input(record: dict) -> Path:
    path = Path(record["path"])
    if sha(path) != record["sha256"]:
        raise ValueError(f"Incorrect source SHA-256 for {path}")
    return path


def verify_frames(render_dir: Path, handoff: Path) -> tuple[dict, dict, dict]:
    receipt = load(render_dir / "render_receipt.json")
    plan = load(verify_input(receipt["render_plan"]))
    base_path = handoff / "appearance/final_render_plan.json"
    base = load(base_path)
    expected_roles = [
        obj | {"role": "shell"} if obj["role"] == "warm_white_thigh" else obj
        for obj in base["objects"]
    ]
    material = plan["showcase_finish"]
    if (material["base_plan_sha256"] != sha(base_path)
            or plan["objects"] != expected_roles
            or len(material["affected_meshes"]) != 4):
        raise ValueError("The showcase plan may only remap the four warm-white hip/knee shapes")
    for key, value in base.items():
        if key != "objects" and plan[key] != value:
            raise ValueError(f"Showcase source drift in {key}")
    for item in plan["sources"].values():
        verify_input(item)

    release = load(handoff / "sailab/training_release.json")
    for key in ("step", "register", "mci"):
        if plan["sources"][key]["sha256"] != release["frozen"][f"{key}_sha256"]:
            raise ValueError(f"Mixed R3 source for {key}")
    score = release["measured"]
    if (release["physical_evt_signed"] or release["finalized_for_training"]
            or score["support_height_exception"]
            or score["support_pass"] != {"cpu": 4, "gpu": 8}
            or score["fold_pass"] != {"cpu": 4, "gpu": 4}
            or score["grip_count"] != 24 or score["tow_preposes"] != 2):
        raise ValueError("Update the poster wording against the current source receipts")

    expected = set(product(THEMES, POSES, plan["cameras"]))
    actual = {}
    for frame in receipt["images"]:
        key = (frame["color"], frame["pose"], frame["view"])
        file = verify_input(frame["image"])
        if key in actual or file.resolve() != (render_dir / ("__".join(key)+".png")).resolve():
            raise ValueError(f"Duplicate or mislabeled source frame {key}")
        with Image.open(file) as image:
            if image.size != (1600, 1600) or image.format != "PNG":
                raise ValueError(f"Unexpected image size or format for {file}")
            image.verify()
        actual[key] = file
    if receipt["engine"] != "EEVEE" or set(actual) != expected or len(actual) != 72:
        raise ValueError("The complete 72-frame native EEVEE studio set is required")
    return actual, plan, release


def copy_portraits(frames: dict) -> list[Path]:
    selected = [
        (f"theme_{name}", (name, "standing", "front_three_quarter")) for name in THEMES
    ] + [
        ("hero_cream", ("cream", "standing", "front_three_quarter")),
        ("single_foot_cream_front34", ("cream", "single_foot_lifted", "front_three_quarter")),
        ("brooding_cream_front34", ("cream", "brooding_197mm", "front_three_quarter")),
        ("brooding_cream_rear34", ("cream", "brooding_197mm", "rear_three_quarter")),
    ]
    paths = []
    for name, frame in selected:
        path = IMG_DIR / f"goose_v03r3_{name}.png"
        shutil.copyfile(frames[frame], path)
        paths.append(path)
    return paths


def compose_pose_color_matrix(frames: dict) -> Path:
    tile, gap = 630, 14
    left, top = 190, 118
    width = left + 3 * tile + 2 * gap + 22
    height = top + 4 * tile + 3 * gap + 70
    image = Image.new("RGB", (width, height), C_CANVAS)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 74), fill=C_DARK)
    draw.text((24, 20), "GOOSE V0.3R3  ·  FOUR FINISHES / THREE POSES",
              font=font(29, bold=True), fill=C_CARD)
    names = {"sky": "Sky", "graphite": "Graphite", "cream": "Warm Cream", "lavender": "Lavender"}
    poses = ("Standing", "Right foot lifted · 54.0 mm", "Flat-foot brooding · 197.001 mm")
    for col, label in enumerate(poses):
        x = left + col * (tile + gap)
        draw.text((x, 84), label, font=font(21, bold=True), fill=C_INK)
    for row, theme in enumerate(THEMES):
        y = top + row * (tile + gap)
        draw.text((20, y + (tile - 28) // 2), names[theme],
                  font=font(22, bold=True), fill=C_INK)
        for col, pose in enumerate(POSES):
            x = left + col * (tile + gap)
            with Image.open(frames[(theme, pose, "front_three_quarter")]) as frame:
                paste_studio_fit(image, frame, (x, y, x + tile, y + tile), radius=12)
    draw.text((24, height - 43), "Same camera and native CAD geometry · digital prototype preview · ankle harness termination pending",
              font=font(17), fill=C_MUTED)
    path = IMG_DIR / "goose_v03r3_color_pose_matrix.png"
    image.save(path, optimize=True)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render-dir", required=True, type=Path)
    parser.add_argument("--handoff", required=True, type=Path)
    args = parser.parse_args()
    frames, plan, release = verify_frames(args.render_dir, args.handoff)
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    portraits = copy_portraits(frames)
    images = portraits + [
        compose_brooding_triptych(),
        compose_four_colorways_squad(),
        compose_flagship_poster(),
        compose_pose_color_matrix(frames),
    ]

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    record = {
        "scope": "Public digital prototype preview",
        "frozen_cad": release["frozen"],
        "runtime_pins_sha256": release["runtime_pins"]["sha256"],
        "training_receipt_sha256": sha(args.handoff / "sailab/training_release.json"),
        "training_admission": "held",
        "physical_evt": "held",
        "visible_interfaces": {"ankle_xt30_short_leads": "Upstream termination and strain relief pending"},
        "numeric_diagnostics": release["measured"],
        "finish_reference": "configs/microduck_four_colorways_005.json",
        "render": {
            "engine": "EEVEE",
            "frames": len(frames),
            "size_px": [1600, 1600],
            "receipt_sha256": sha(args.render_dir / "render_receipt.json"),
            "finish": plan["showcase_finish"],
            "geometry_sha256": plan["meshes"]["sha256"],
        },
        "assets": {file.name: sha(file) for file in images},
    }
    (EVIDENCE_DIR / "showcase_receipt.json").write_text(json.dumps(record, indent=2) + "\n")
    for file in images:
        print(f"Wrote {file.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
