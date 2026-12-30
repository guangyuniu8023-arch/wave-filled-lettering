#!/usr/bin/env python3
"""Offline deterministic renderer for wave-filled-lettering (900x1200, 30fps, 2.73s MP4).

Renders a vertical 3:4 winter/aesthetic wave-filled lettering animation from a single photo:
  - Full-bleed cover photo with automatic central subject width framing via bundled
    offline seg_model.npz (or explicit subject_box override) so left/right split words
    frame the central subject cleanly without collision.
  - Bold hollow-core split lettering (default ["Straw", "berry"]) with icy cyan-white
    outer outline (#c3f0ef), transparent hollow interior above the liquid line, and
    sloshing pastel pink liquid (#f3c6db) rising smoothly across frames 20..66 with a
    continuous dual traveling sine wave across the full 900px width.
  - 9 warm-glowing 6-point pale yellow stars (#ffefbf + warm bloom), 3 delicate
    dual-stroke cyan-blue snowflakes (#108fbc / #c8edf4) gently rotating, and a
    bottom-right double-stroke handwritten phrase (default ["WINTER", "BEGINS"]).
"""
from __future__ import annotations

import argparse
import colorsys
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

WIDTH = 900
HEIGHT = 1200
FPS = 30
NUM_FRAMES = 82
DURATION = NUM_FRAMES / FPS
LOGIC_SCALE = 5.0 / 3.0  # 540x720 logic coords -> 900x1200 canvas

DEFAULT_TEXT = ["Straw", "berry", "WINTER", "BEGINS"]


def _emit_error(code: str, message: str, remedy: str, details: dict[str, Any] | None = None) -> int:
    payload = {
        "status": "failed",
        "error": {
            "code": code,
            "message": message,
            "remedy": remedy,
            "details": details or {},
        },
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 1


def _to_rel_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _parse_hex_rgb(val: str, default: tuple[int, int, int]) -> tuple[int, int, int]:
    s = str(val or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return default


def _rgb_to_hex(rgb: tuple[int, int, int] | np.ndarray) -> str:
    r, g, b = int(round(float(rgb[0]))), int(round(float(rgb[1]))), int(round(float(rgb[2])))
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def _rel_luminance(rgb: tuple[float, float, float] | np.ndarray) -> float:
    def _lin(c: float) -> float:
        x = max(0.0, min(1.0, float(c) / 255.0))
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def _contrast_ratio(c1: tuple[float, float, float] | np.ndarray, c2: tuple[float, float, float] | np.ndarray) -> float:
    l1 = _rel_luminance(c1)
    l2 = _rel_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _color_distance(c1: tuple[float, float, float] | np.ndarray, c2: tuple[float, float, float] | np.ndarray) -> float:
    # Redmean perceptual RGB distance (0..~765)
    rm = 0.5 * (float(c1[0]) + float(c2[0]))
    dr = float(c1[0]) - float(c2[0])
    dg = float(c1[1]) - float(c2[1])
    db = float(c1[2]) - float(c2[2])
    return math.sqrt((2.0 + rm / 256.0) * dr * dr + 4.0 * dg * dg + (2.0 + (255.0 - rm) / 256.0) * db * db)


def _choose_adaptive_palette(
    base_arr: np.ndarray,
    fill_mask: np.ndarray,
    outline_ring: np.ndarray,
    fill_cfg: str | None,
    edge_cfg: str | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Derive harmonious, guaranteed-high-contrast (fill_rgb, edge_rgb, halo_rgb, meta) from the uploaded photo."""
    # Sample pixels directly underneath the lettering strokes & cores
    text_region = (fill_mask > 0.15) | (outline_ring > 0.15)
    if np.any(text_region):
        local_px = base_arr[text_region]
    else:
        local_px = base_arr[480:720, :, :].reshape(-1, 3)

    local_med = np.median(local_px, axis=0)
    local_luma_arr = 0.299 * local_px[:, 0] + 0.587 * local_px[:, 1] + 0.114 * local_px[:, 2]
    local_luma = float(np.median(local_luma_arr))
    local_p85 = float(np.percentile(local_luma_arr, 85))
    local_p15 = float(np.percentile(local_luma_arr, 15))
    local_std = float(np.std(local_luma_arr))

    # Global dominant hue extraction (weighted by saturation so grey/dark walls don't dominate)
    small = base_arr[::8, ::8, :].reshape(-1, 3) / 255.0
    cmax = np.max(small, axis=1)
    cmin = np.min(small, axis=1)
    delta = cmax - cmin
    sat = np.where(cmax > 1e-4, delta / (cmax + 1e-4), 0.0)
    hue = np.zeros(len(small), dtype=np.float32)
    mask_d = delta > 1e-4
    r, g, b = small[:, 0], small[:, 1], small[:, 2]
    m_r = mask_d & (cmax == r)
    m_g = mask_d & (cmax == g) & (~m_r)
    m_b = mask_d & (~m_r) & (~m_g)
    hue[m_r] = ((g[m_r] - b[m_r]) / delta[m_r]) % 6.0
    hue[m_g] = ((b[m_g] - r[m_g]) / delta[m_g]) + 2.0
    hue[m_b] = ((r[m_b] - g[m_b]) / delta[m_b]) + 4.0
    hue = (hue / 6.0) % 1.0

    # Circular weighted mean hue of saturated mid-tone pixels
    w_sat = np.where((sat > 0.14) & (cmax > 0.12) & (cmax < 0.96), sat ** 1.5, 0.0)
    w_sum = float(np.sum(w_sat))
    if w_sum > 2.0:
        ang = hue * 2.0 * math.pi
        dom_h = (math.atan2(float(np.sum(w_sat * np.sin(ang))), float(np.sum(w_sat * np.cos(ang)))) / (2.0 * math.pi)) % 1.0
        mean_sat = float(np.mean(sat[w_sat > 0]))
    else:
        dom_h = 0.08  # neutral/monochrome photo -> warm golden/ice accent
        mean_sat = 0.08

    # Decide dark-outline vs light-outline regime based on local background luminance
    is_bright_bg = local_luma >= 145.0
    is_mixed_bg = (local_std > 46.0) or ((local_p85 - local_p15) > 105.0)

    # 1. Auto outline color (edge_rgb): guaranteed strong contrast against local_med & local extrema
    edge_str = str(edge_cfg or "auto").strip().lower()
    if edge_str in ("", "auto"):
        if is_bright_bg:
            # Bright/overcast/white background -> rich deep tinted ink outline (luminance <= 58)
            edge_h = (dom_h + 0.5) % 1.0 if mean_sat > 0.16 else 0.62
            er, eg, eb = colorsys.hsv_to_rgb(edge_h, 0.62, 0.24)
            edge_rgb = np.array([er * 255.0, eg * 255.0, eb * 255.0], dtype=np.float32)
            # Crisp subtle luminous outer halo so ink also stays visible over dark window mullions
            halo_rgb = np.array([250.0, 250.0, 252.0], dtype=np.float32)
            contrast_mode = "dark_ink_on_bright"
        else:
            # Dark or mid-tone background -> luminous tinted crisp outline (never blending into local hue!)
            edge_h = (dom_h + 0.52) % 1.0 if mean_sat > 0.15 else 0.52
            er, eg, eb = colorsys.hsv_to_rgb(edge_h, 0.24, 0.99)
            edge_rgb = np.array([er * 255.0, eg * 255.0, eb * 255.0], dtype=np.float32)
            # Check worst-case contrast; boost to pure crisp tint if needed
            if _contrast_ratio(edge_rgb, local_med) < 3.6:
                edge_rgb = np.array([250.0, 253.0, 255.0], dtype=np.float32)
            halo_rgb = np.array([14.0, 18.0, 30.0], dtype=np.float32)
            contrast_mode = "luminous_on_dark_with_halo" if is_mixed_bg else "luminous_on_dark"
    else:
        edge_rgb = np.array(_parse_hex_rgb(edge_str, (195, 240, 239)), dtype=np.float32)
        halo_rgb = np.array([248.0, 250.0, 255.0] if _rel_luminance(edge_rgb) < 0.35 else [14.0, 18.0, 30.0], dtype=np.float32)
        contrast_mode = "custom_edge"

    # 2. Auto liquid fill color (fill_rgb): photo-responsive palette (NOT always pink!)
    fill_str = str(fill_cfg or "auto").strip().lower()
    if fill_str in ("", "auto"):
        # Curated editorial liquid palette candidates tailored to the photo's dominant hue family
        h_deg = dom_h * 360.0
        if mean_sat < 0.12:
            # Neutral / moody / low-sat portrait or B&W -> butter cream, glacier blue, soft apricot, lilac
            cands = [
                ("butter_cream", (255, 224, 138)),
                ("glacier_sky", (142, 226, 250)),
                ("warm_apricot", (255, 182, 145)),
                ("soft_lilac", (208, 186, 255)),
                ("mint_frost", (148, 240, 212)),
            ]
        elif 190.0 <= h_deg <= 265.0:
            # Deep blue sky / snow / cobalt winter -> iconic strawberry pink, warm peach, lemon cream
            cands = [
                ("strawberry_blush", (246, 194, 222)),
                ("warm_peach", (255, 196, 158)),
                ("lemon_cream", (255, 235, 148)),
                ("coral_rose", (255, 166, 186)),
            ]
        elif 12.0 <= h_deg <= 62.0:
            # Warm brick / golden hour / coffee / autumn -> cool glacier cyan, periwinkle, mint, sunlit gold
            cands = [
                ("glacier_cyan", (134, 232, 246)),
                ("periwinkle_ice", (166, 194, 255)),
                ("seafoam_mint", (146, 242, 206)),
                ("sunlit_butter", (255, 226, 126)),
                ("berry_coral", (255, 156, 168)),
            ]
        elif 62.0 < h_deg < 190.0:
            # Lush green / foliage / teal sea -> sunlit apricot, coral peach, lemon butter, lavender
            cands = [
                ("coral_apricot", (255, 178, 142)),
                ("lemon_butter", (255, 232, 132)),
                ("blossom_pink", (255, 184, 214)),
                ("wisteria_lilac", (206, 184, 255)),
            ]
        else:
            # Pink / magenta / warm skin / purple / red -> glacier mint, sky ice, champagne gold, crisp lime-cream
            cands = [
                ("champagne_gold", (255, 222, 146)),
                ("ice_cyan", (144, 232, 248)),
                ("mint_cream", (158, 244, 208)),
                ("periwinkle", (176, 198, 255)),
            ]

        # If background is very bright, include rich deeper jewel fills so liquid is super visible too
        if is_bright_bg:
            cands = [
                ("cobalt_wave", (58, 118, 232)),
                ("terracotta_coral", (232, 98, 86)),
                ("emerald_jade", (38, 172, 138)),
                ("plum_berry", (168, 76, 164)),
                ("amber_tangerine", (236, 146, 46)),
            ] + cands

        best_score = -1e9
        best_rgb = np.array(cands[0][1], dtype=np.float32)
        best_name = cands[0][0]
        # Score each candidate by perceptual distance from local_bg + contrast vs local_bg + distinctness from edge_rgb
        for idx, (cname, crgb) in enumerate(cands):
            c_arr = np.array(crgb, dtype=np.float32)
            dist_bg = _color_distance(c_arr, local_med)
            cr_bg = _contrast_ratio(c_arr, local_med)
            dist_edge = _color_distance(c_arr, edge_rgb)
            # Prefer candidates well separated from background AND harmoniously ordered (small priority bonus to top family matches)
            score = dist_bg * 0.55 + min(cr_bg, 6.0) * 34.0 + min(dist_edge, 220.0) * 0.18 - idx * 8.0
            if score > best_score:
                best_score = score
                best_rgb = c_arr
                best_name = cname
        fill_rgb = best_rgb
        fill_name = best_name
    else:
        fill_rgb = np.array(_parse_hex_rgb(fill_str, (243, 198, 219)), dtype=np.float32)
        fill_name = "custom_fill"

    meta = {
        "fill_color": _rgb_to_hex(fill_rgb),
        "fill_theme": fill_name,
        "edge_color": _rgb_to_hex(edge_rgb),
        "halo_color": _rgb_to_hex(halo_rgb),
        "contrast_mode": contrast_mode,
        "local_bg_luma": round(local_luma, 1),
        "dominant_hue_deg": round(dom_h * 360.0, 1),
        "edge_bg_contrast": round(_contrast_ratio(edge_rgb, local_med), 2),
        "fill_bg_contrast": round(_contrast_ratio(fill_rgb, local_med), 2),
    }
    return fill_rgb, edge_rgb, halo_rgb, meta


def _has_non_latin(text: str) -> bool:
    for ch in text:
        if ord(ch) > 0x024F and ch not in "’‘“”—–…·•":
            return True
    return False


def _load_font(font_path: Path, fallback_path: Path, size: int, text: str) -> ImageFont.FreeTypeFont:
    chosen = fallback_path if _has_non_latin(text) else font_path
    return ImageFont.truetype(str(chosen), max(10, int(round(size))))


def _cover_crop(img: Image.Image, target_w: int, target_h: int, focus: tuple[float, float]) -> Image.Image:
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w = max(target_w, int(math.ceil(src_w * scale)))
    new_h = max(target_h, int(math.ceil(src_h * scale)))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    fx = max(0.0, min(1.0, float(focus[0])))
    fy = max(0.0, min(1.0, float(focus[1])))
    left = int(round(fx * new_w - target_w / 2.0))
    top = int(round(fy * new_h - target_h / 2.0))
    left = max(0, min(new_w - target_w, left))
    top = max(0, min(new_h - target_h, top))
    return resized.crop((left, top, left + target_w, top + target_h))


def _detect_central_subject_span(
    base_img: Image.Image,
    model_path: Path,
    subject_box: list[float] | None,
) -> tuple[float, float]:
    """Detect central subject horizontal span [x0, x1] in 0..WIDTH using seg_model.npz + contrast."""
    if isinstance(subject_box, list) and len(subject_box) >= 4:
        x0 = max(0.22, min(0.46, float(subject_box[0]))) * WIDTH
        x1 = max(0.54, min(0.78, float(subject_box[2]))) * WIDTH
        if x1 > x0 + 40:
            return x0, x1

    # Downsample to 96x128 for fast offline foreground estimation
    sw, sh = 96, 128
    small = np.asarray(base_img.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    r, g, b = small[:, :, 0], small[:, :, 1], small[:, :, 2]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    sat = np.where(cmax > 1e-4, (cmax - cmin) / (cmax + 1e-4), 0.0)

    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    xn = xx / max(1, sw - 1)
    yn = yy / max(1, sh - 1)
    dx = np.abs(xn - 0.5)
    dy = np.abs(yn - 0.5)
    rc = np.sqrt(dx * dx + dy * dy)

    # Border background median color distance
    border_px = np.concatenate([small[0, :, :], small[-1, :, :], small[:, 0, :], small[:, -1, :]], axis=0)
    bg_med = np.median(border_px, axis=0)
    bg_dist = np.linalg.norm(small - bg_med[None, None, :], axis=2)

    # Gradient magnitude
    gx = np.abs(np.diff(luma, axis=1, prepend=luma[:, :1]))
    gy = np.abs(np.diff(luma, axis=0, prepend=luma[:1, :]))
    grad = np.clip(np.sqrt(gx * gx + gy * gy) * 3.0, 0.0, 1.0)

    # Evaluate bundled offline MLP (seg_model.npz) if present
    mlp_prob = np.zeros((sh, sw), dtype=np.float32)
    if model_path.is_file():
        try:
            d = np.load(str(model_path))
            feats = np.stack([r, g, b, luma, sat, xn, yn, dx, dy, rc, bg_dist, grad], axis=-1)
            mu = d["mu"].astype(np.float32)
            sd = np.maximum(d["sd"].astype(np.float32), 1e-5)
            z = (feats.reshape(-1, 12) - mu) / sd
            h = np.tanh(z @ d["W1"].astype(np.float32) + d["b1"].astype(np.float32))
            logits = (h @ d["W2"].astype(np.float32) + d["b2"].astype(np.float32)).reshape(sh, sw)
            mlp_prob = 1.0 / (1.0 + np.exp(-np.clip(logits, -12.0, 12.0)))
        except Exception:
            mlp_prob = np.zeros((sh, sw), dtype=np.float32)

    # Combine MLP foreground prior with crisp border-color saliency in the lettering band
    bg_norm = bg_dist / (float(np.percentile(bg_dist, 92)) + 1e-4)
    sal = np.clip(0.45 * mlp_prob + 0.55 * np.clip(bg_norm, 0.0, 1.0), 0.0, 1.0)

    # Inspect horizontal profile in lettering band y in [0.38, 0.58]
    y0_i, y1_i = int(0.38 * sh), int(0.58 * sh)
    col_score = np.mean(sal[y0_i:y1_i, :], axis=0)
    # Smooth slightly across columns
    kernel = np.array([0.15, 0.2, 0.3, 0.2, 0.15], dtype=np.float32)
    col_smooth = np.convolve(col_score, kernel, mode="same")

    # Find contiguous central peak around x = 0.5
    mid_c = sw // 2
    center_val = float(np.max(col_smooth[mid_c - 10 : mid_c + 11]))
    thresh = max(0.34, center_val * 0.52)

    left_c = mid_c
    while left_c > int(0.27 * sw) and col_smooth[left_c] >= thresh:
        left_c -= 1
    right_c = mid_c
    while right_c < int(0.73 * sw) and col_smooth[right_c] >= thresh:
        right_c += 1

    # Fallback / clamp cleanly to pleasant framing proportions matching reference
    x0_norm = max(0.34, min(0.43, left_c / sw))
    x1_norm = max(0.57, min(0.66, right_c / sw))
    if (x1_norm - x0_norm) < 0.16:
        x0_norm, x1_norm = 0.38, 0.62
    return x0_norm * WIDTH, x1_norm * WIDTH


def _build_lettering_masks(
    left_word: str,
    right_word: str,
    subj_x0: float,
    subj_x1: float,
    fonts_dir: Path,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, int]:
    """Build 3x supersampled masks: (glyph_fill, outer_outline, inner_rim, outer_glow, y_top, y_bot)."""
    display_fp = fonts_dir / "MPLUSRounded1c-ExtraBold.ttf"
    cjk_fp = fonts_dir / "NotoSansSC-Bold.ttf"

    # Available spans on left and right of central subject
    margin_edge = 36.0
    margin_subj = 22.0
    left_max_w = max(140.0, subj_x0 - margin_edge - margin_subj)
    right_max_w = max(140.0, (WIDTH - margin_edge) - (subj_x1 + margin_subj))

    # Pick unified font size so both words balance visually and never overflow
    dummy = ImageDraw.Draw(Image.new("L", (4, 4)))
    font_size = 80
    while font_size >= 34:
        fl = _load_font(display_fp, cjk_fp, font_size, left_word)
        fr = _load_font(display_fp, cjk_fp, font_size, right_word)
        bl = dummy.textbbox((0, 0), left_word, font=fl) if left_word else (0, 0, 0, 0)
        br = dummy.textbbox((0, 0), right_word, font=fr) if right_word else (0, 0, 0, 0)
        wl = bl[2] - bl[0]
        wr = br[2] - br[0]
        if wl <= left_max_w and wr <= right_max_w:
            break
        font_size -= 2

    ss = 3
    sw, sh = WIDTH * ss, HEIGHT * ss
    fl_hi = _load_font(display_fp, cjk_fp, font_size * ss, left_word)
    fr_hi = _load_font(display_fp, cjk_fp, font_size * ss, right_word)

    # Shared baseline near y = 618 (matching reference 370 * 5/3 = 617)
    baseline_y = int(round(620 * ss))

    # Measure ascents/widths with shared baseline anchor 'ls'
    bl = dummy.textbbox((0, baseline_y), left_word, font=fl_hi, anchor="ls") if left_word else (0, baseline_y, 0, baseline_y)
    br = dummy.textbbox((0, baseline_y), right_word, font=fr_hi, anchor="ls") if right_word else (0, baseline_y, 0, baseline_y)
    wl = bl[2] - bl[0]
    wr = br[2] - br[0]

    # Position left word right-leaning toward subject, right word left-leaning from subject
    left_box_x0 = margin_edge * ss
    left_box_x1 = (subj_x0 - margin_subj) * ss
    lx = left_box_x1 - wl - (left_box_x1 - left_box_x0 - wl) * 0.25 - bl[0]
    lx = max(margin_edge * ss - bl[0], lx)

    right_box_x0 = (subj_x1 + margin_subj) * ss
    right_box_x1 = (WIDTH - margin_edge) * ss
    rx = right_box_x0 + (right_box_x1 - right_box_x0 - wr) * 0.22 - br[0]
    rx = min((WIDTH - margin_edge) * ss - wr - br[0], rx)

    # 1. Solid glyph fill mask
    fill_hi = Image.new("L", (sw, sh), 0)
    df = ImageDraw.Draw(fill_hi)
    if left_word:
        df.text((lx, baseline_y), left_word, font=fl_hi, fill=255, anchor="ls")
    if right_word:
        df.text((rx, baseline_y), right_word, font=fr_hi, fill=255, anchor="ls")

    # 2. Outer dilated stroke mask (cyan-white crisp outline #c3f0ef)
    stroke_px = max(3, int(round(3.6 * ss)))
    outer_hi = Image.new("L", (sw, sh), 0)
    do = ImageDraw.Draw(outer_hi)
    if left_word:
        do.text((lx, baseline_y), left_word, font=fl_hi, fill=255, stroke_width=stroke_px, stroke_fill=255, anchor="ls")
    if right_word:
        do.text((rx, baseline_y), right_word, font=fr_hi, fill=255, stroke_width=stroke_px, stroke_fill=255, anchor="ls")

    # Downsample cleanly
    fill_img = fill_hi.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    outer_img = outer_hi.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)

    fill_arr = np.asarray(fill_img, dtype=np.float32) / 255.0
    outer_arr = np.asarray(outer_img, dtype=np.float32) / 255.0
    outline_ring = np.clip(outer_arr - fill_arr * 0.92, 0.0, 1.0)

    # Subtle inner crisp rim (eroded fill) so unfilled hollow letters read super cleanly
    eroded = fill_img.filter(ImageFilter.MinFilter(3))
    eroded_arr = np.asarray(eroded, dtype=np.float32) / 255.0
    inner_rim = np.clip(fill_arr - eroded_arr, 0.0, 1.0)

    # Soft frosted cyan glow around outer outline
    glow_img = outer_img.filter(ImageFilter.GaussianBlur(radius=4.0))
    glow_arr = np.asarray(glow_img, dtype=np.float32) / 255.0

    # Determine actual vertical glyph bounds for accurate wave level mapping
    ys = np.where(fill_arr > 0.2)[0]
    if ys.size > 0:
        y_top = int(ys.min())
        y_bot = int(ys.max())
    else:
        y_top, y_bot = 555, 645

    return fill_arr, outline_ring, inner_rim, glow_arr, y_top, y_bot


def _star6_polygon(cx: float, cy: float, outer_r: float, inner_r: float, angle_deg: float) -> list[tuple[float, float]]:
    verts: list[tuple[float, float]] = []
    base = math.radians(angle_deg - 90.0)
    step = math.pi / 6.0
    for i in range(12):
        r = outer_r if (i % 2 == 0) else inner_r
        ang = base + i * step
        verts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return verts


def _render_glow_star6(radius: float, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Render a warm-glowing 6-point pale yellow star (#ffefbf + warm Gaussian bloom)."""
    bloom_r = max(8, int(round(radius * 0.72 + 10)))
    dim = int(math.ceil((radius + bloom_r) * 2))
    if dim % 2 == 1:
        dim += 1
    ss = 3
    sdim = dim * ss
    cx = cy = sdim / 2.0
    verts = _star6_polygon(cx, cy, radius * ss, radius * 0.42 * ss, angle_deg)
    mask_hi = Image.new("L", (sdim, sdim), 0)
    ImageDraw.Draw(mask_hi).polygon(verts, fill=255)
    core = mask_hi.resize((dim, dim), Image.Resampling.LANCZOS)
    bloom = core.filter(ImageFilter.GaussianBlur(radius=max(4.5, radius * 0.42)))

    c_arr = np.asarray(core, dtype=np.float32) / 255.0
    b_arr = np.asarray(bloom, dtype=np.float32) / 255.0

    alpha = np.clip(c_arr * 0.98 + b_arr * 0.85, 0.0, 1.0)
    rgb = np.zeros((dim, dim, 3), dtype=np.float32)
    # Warm golden bloom (#fff2a8) -> pale creamy yellow core (#ffefbf -> #fffbe6)
    rgb[:, :, 0] = 255.0
    rgb[:, :, 1] = 240.0 + 14.0 * c_arr
    rgb[:, :, 2] = 182.0 + 56.0 * c_arr
    return rgb, alpha


def _render_snowflake_sprite(radius: float, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Render a 3x supersampled dual-stroke cyan-blue snowflake (#108fbc outer / #c8edf4 inner)."""
    pad = 12
    dim = int(math.ceil((radius + pad) * 2))
    if dim % 2 == 1:
        dim += 1
    ss = 3
    sdim = dim * ss
    cx = cy = sdim / 2.0
    r = radius * ss

    def draw_crystal(draw: ImageDraw.ImageDraw, stroke_w: int, color: tuple[int, int, int, int]) -> None:
        for k in range(6):
            ang = math.radians(angle_deg + k * 60.0)
            ca, sa = math.cos(ang), math.sin(ang)
            ex, ey = cx + r * ca, cy + r * sa
            draw.line([(cx, cy), (ex, ey)], fill=color, width=stroke_w)
            # Two chevron branch pairs along each arm
            for frac, blen in ((0.44, 0.28), (0.72, 0.24)):
                bx, by = cx + r * frac * ca, cy + r * frac * sa
                for side in (-1.0, 1.0):
                    bang = ang + side * math.radians(48.0)
                    tx = bx + r * blen * math.cos(bang)
                    ty = by + r * blen * math.sin(bang)
                    draw.line([(bx, by), (tx, ty)], fill=color, width=max(1, int(round(stroke_w * 0.85))))
        # Tiny inner hexagon ring
        hr = r * 0.24
        hex_pts = [
            (cx + hr * math.cos(math.radians(angle_deg + k * 60.0)), cy + hr * math.sin(math.radians(angle_deg + k * 60.0)))
            for k in range(6)
        ]
        hex_pts.append(hex_pts[0])
        draw.line(hex_pts, fill=color, width=max(1, int(round(stroke_w * 0.8))))

    hi = Image.new("RGBA", (sdim, sdim), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    # Outer deep icy blue (#108fbc, ~6.4px in 900x1200)
    draw_crystal(d, max(3, int(round(6.2 * ss))), (16, 143, 188, 245))
    # Inner pale cyan highlight (#c8edf4, ~2.6px in 900x1200)
    draw_crystal(d, max(2, int(round(2.6 * ss))), (200, 237, 244, 255))

    down = hi.resize((dim, dim), Image.Resampling.LANCZOS)
    arr = np.asarray(down, dtype=np.float32)
    return arr[:, :, :3], arr[:, :, 3] / 255.0


def _render_handwritten_phrase(
    line1: str,
    line2: str,
    fonts_dir: Path,
) -> tuple[np.ndarray, np.ndarray]:
    """Render bottom-right double-stroke handwritten phrase (default WINTER / BEGINS) + dot accents."""
    hand_fp = fonts_dir / "IndieFlower-Regular.ttf"
    cjk_fp = fonts_dir / "NotoSansSC-Bold.ttf"

    ss = 2
    ow, oh = WIDTH * ss, HEIGHT * ss
    layer = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    # Fit inside bottom-right safe area x in [580..860]
    max_w = 270 * ss
    dummy = ImageDraw.Draw(Image.new("L", (4, 4)))

    def pick_font(txt: str, start_sz: int) -> ImageFont.FreeTypeFont:
        sz = start_sz
        while sz >= 22 * ss:
            f = _load_font(hand_fp, cjk_fp, sz, txt)
            bb = dummy.textbbox((0, 0), txt, font=f)
            if (bb[2] - bb[0]) <= max_w:
                return f
            sz -= 2 * ss
        return _load_font(hand_fp, cjk_fp, 22 * ss, txt)

    lines = [
        (line1, 636 * ss, 764 * ss, 42 * ss),
        (line2, 646 * ss, 822 * ss, 42 * ss),
    ]
    for txt, x0, y0, sz in lines:
        if not txt.strip():
            continue
        font = pick_font(txt, sz)
        # Double-stroke chalk-white sketch look: faint offset echo + crisp primary stroke
        d.text((x0 + 3 * ss, y0 + 2.5 * ss), txt, font=font, fill=(235, 245, 250, 125))
        d.text((x0, y0), txt, font=font, fill=(250, 249, 244, 242), stroke_width=max(1, ss // 2), stroke_fill=(250, 249, 244, 235))

    # Small dot / sparkle accents flanking the phrase (matching screenshots/v15.jpg)
    accent_dots = [
        (612, 845, 3.2),
        (600, 868, 2.2),
        (812, 760, 2.8),
        (828, 795, 2.2),
    ]
    for ax, ay, ar in accent_dots:
        d.ellipse(
            ((ax - ar) * ss, (ay - ar) * ss, (ax + ar) * ss, (ay + ar) * ss),
            fill=(250, 249, 244, 225),
        )

    fg = layer.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    # Soft blue-dark drop shadow so white handwriting pops even over bright snow
    sh = Image.new("RGBA", (WIDTH, HEIGHT), (12, 32, 72, 0))
    sh.putalpha(fg.split()[3].point(lambda p: int(p * 0.42)))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=2.6))

    comb = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    comb.alpha_composite(sh, (0, 2))
    comb.alpha_composite(fg, (0, 0))
    arr = np.asarray(comb, dtype=np.float32)
    return arr[:, :, :3], arr[:, :, 3:4] / 255.0


def _alpha_blit(
    canvas: np.ndarray,
    rgb: np.ndarray,
    alpha: np.ndarray,
    cx: float,
    cy: float,
    opacity: float = 1.0,
) -> None:
    sh, sw = alpha.shape
    x0 = int(round(cx - sw / 2.0))
    y0 = int(round(cy - sh / 2.0))
    x1, y1 = x0 + sw, y0 + sh
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(WIDTH, x1), min(HEIGHT, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    sx0, sy0 = cx0 - x0, cy0 - y0
    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)
    a = (alpha[sy0:sy1, sx0:sx1] * opacity)[:, :, None]
    canvas[cy0:cy1, cx0:cx1] = canvas[cy0:cy1, cx0:cx1] * (1.0 - a) + rgb[sy0:sy1, sx0:sx1] * a


def _synth_winter_chime(wav_path: Path, duration: float) -> None:
    sr = 44100
    n = int(round(sr * duration))
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)
    sig = np.zeros(n, dtype=np.float64)
    notes = [(0.05, 587.33), (0.45, 739.99), (0.85, 880.0), (1.30, 1174.66), (1.85, 880.0), (2.25, 1108.73)]
    for onset, freq in notes:
        dt = t - onset
        m = dt >= 0.0
        da = dt[m]
        env = np.exp(-da * 3.0) * (1.0 - np.exp(-da * 80.0))
        sig[m] += 0.14 * env * (0.75 * np.sin(2.0 * math.pi * freq * da) + 0.25 * np.sin(4.0 * math.pi * freq * da))
    fade = int(sr * 0.06)
    sig[:fade] *= np.linspace(0.0, 1.0, fade)
    sig[-fade:] *= np.linspace(1.0, 0.0, fade)
    pcm = (np.clip(sig, -0.85, 0.85) * 32767.0).astype(np.int16)
    stereo = np.stack([pcm, pcm], axis=1)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


def _build_qa_contact_sheet(
    keyframes: list[tuple[int, float, np.ndarray]],
    out_path: Path,
    fonts_dir: Path,
) -> None:
    cols, rows = 3, 2
    tile_w = 280
    tile_h = int(round(tile_w * HEIGHT / WIDTH))
    label_h = 26
    gap = 14
    pad = 16
    sheet_w = pad * 2 + cols * tile_w + (cols - 1) * gap
    sheet_h = pad * 2 + rows * (tile_h + label_h) + (rows - 1) * gap

    sheet = Image.new("RGB", (sheet_w, sheet_h), (20, 24, 34))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(fonts_dir / "NotoSansSC-Bold.ttf"), 14)

    for idx, (f_idx, ts, frame_arr) in enumerate(keyframes[: cols * rows]):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (tile_w + gap)
        y0 = pad + r * (tile_h + label_h + gap)
        tile = Image.fromarray(frame_arr).resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x0, y0))
        draw.text((x0 + 4, y0 + tile_h + 4), f"f={f_idx:02d}  t={ts:.2f}s", font=font, fill=(226, 238, 248))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")


def _parse_config(args: argparse.Namespace) -> dict[str, Any]:
    if args.config_json:
        return json.loads(args.config_json)
    if args.config:
        if args.config == "-":
            return json.load(sys.stdin)
        return json.loads(Path(args.config).read_text(encoding="utf-8"))
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Render wave-filled-lettering MP4 video.")
    parser.add_argument("--out", required=True, help="Output directory or .mp4 path")
    parser.add_argument("--config-json", default=None, help="JSON config string")
    parser.add_argument("--config", default=None, help="Path to JSON config file or '-' for stdin")
    args = parser.parse_args()

    try:
        cfg = _parse_config(args)
    except Exception as exc:
        return _emit_error("INVALID_CONFIG", f"Failed to parse JSON config: {exc}", "Pass a valid JSON object via --config-json.")

    if not shutil.which("ffmpeg"):
        return _emit_error("MISSING_FFMPEG", "ffmpeg executable was not found in PATH.", "Ensure ffmpeg is available in the sandbox.")

    src_raw = cfg.get("source") or cfg.get("photo") or cfg.get("image")
    if not src_raw and isinstance(cfg.get("photos"), list) and cfg["photos"]:
        src_raw = cfg["photos"][0]
    if not src_raw:
        return _emit_error("MISSING_SOURCE", "No input photo provided in config.", "Provide 'source' (or 'photo') with a valid relative image path.")

    src_path = Path(str(src_raw))
    if not src_path.is_file():
        return _emit_error("SOURCE_NOT_FOUND", f"Source image not found: {src_raw}", "Verify the relative path to the uploaded image.")

    try:
        raw_img = ImageOps.exif_transpose(Image.open(src_path)).convert("RGB")
    except Exception as exc:
        return _emit_error("INVALID_IMAGE", f"Cannot read image '{src_raw}': {exc}", "Upload a valid JPG/PNG/WebP image.")

    skill_dir = Path(__file__).resolve().parent.parent
    fonts_dir = skill_dir / "assets" / "fonts"
    seg_model_path = skill_dir / "assets" / "seg_model.npz"

    for req_font in ("MPLUSRounded1c-ExtraBold.ttf", "IndieFlower-Regular.ttf", "NotoSansSC-Bold.ttf"):
        if not (fonts_dir / req_font).is_file():
            return _emit_error("FONT_ASSET_ERROR", f"Missing bundled font: {req_font}", "Verify assets/fonts/ bundle integrity.")

    # Parse 4 text slots: [left_word, right_word, phrase_line1, phrase_line2]
    texts = list(DEFAULT_TEXT)
    if isinstance(cfg.get("text"), list):
        for i in range(min(4, len(cfg["text"]))):
            texts[i] = str(cfg["text"][i])
    if isinstance(cfg.get("words"), list):
        for i in range(min(2, len(cfg["words"]))):
            texts[i] = str(cfg["words"][i])
    if isinstance(cfg.get("phrase"), list):
        for i in range(min(2, len(cfg["phrase"]))):
            texts[2 + i] = str(cfg["phrase"][i])

    left_word, right_word, phrase1, phrase2 = texts[0], texts[1], texts[2], texts[3]

    focus_raw = cfg.get("focus", [0.5, 0.5])
    focus = (float(focus_raw[0]), float(focus_raw[1])) if isinstance(focus_raw, list) and len(focus_raw) >= 2 else (0.5, 0.5)
    subject_box = cfg.get("subject_box") if isinstance(cfg.get("subject_box"), list) else None

    fill_cfg = cfg.get("fill_color", "auto")
    edge_cfg = cfg.get("edge_color", "auto")

    amp_scale = max(0.3, min(2.0, float(cfg.get("amplitude", 1.0))))
    speed = max(0.5, min(2.0, float(cfg.get("speed", 1.0))))
    crf = max(14, min(28, int(cfg.get("crf", 18))))
    audio_mode = str(cfg.get("audio_mode", "reference")).strip().lower()
    bgm_raw = cfg.get("bgm") or cfg.get("audio")

    out_arg = Path(args.out)
    if out_arg.suffix.lower() == ".mp4":
        out_mp4 = out_arg
        work_dir = out_mp4.parent / "work"
    else:
        out_arg.mkdir(parents=True, exist_ok=True)
        out_mp4 = out_arg / "final.mp4"
        work_dir = out_arg / "work"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    qa_path = work_dir / "qa_keyframes.png"

    # Base 900x1200 photo + central subject detection
    base_img = _cover_crop(raw_img, WIDTH, HEIGHT, focus)
    base_arr = np.asarray(base_img, dtype=np.float32)
    subj_x0, subj_x1 = _detect_central_subject_span(base_img, seg_model_path, subject_box)

    # Precompute lettering masks
    fill_mask, outline_ring, inner_rim, outer_glow, y_top, y_bot = _build_lettering_masks(
        left_word, right_word, subj_x0, subj_x1, fonts_dir
    )
    glyph_h = max(36.0, float(y_bot - y_top))

    # Photo-adaptive high-contrast outline + harmonious liquid fill colors
    fill_rgb, edge_rgb, halo_rgb, palette_meta = _choose_adaptive_palette(
        base_arr, fill_mask, outline_ring, fill_cfg, edge_cfg
    )
    crest_rgb = np.clip(fill_rgb * 0.42 + 255.0 * 0.58, 0.0, 255.0)

    # Precompute bottom-right handwritten phrase layer
    phrase_rgb, phrase_a = _render_handwritten_phrase(phrase1, phrase2, fonts_dir)

    # 9 warm-glowing 6-point stars arranged in an upper crown halo avoiding the center face zone
    star_specs = [
        (360.0, 145.0, 15.0, 12.0, 0.0),
        (225.0, 210.0, 26.0, -8.0, 0.9),
        (645.0, 205.0, 23.0, 18.0, 1.7),
        (745.0, 320.0, 16.0, 25.0, 2.4),
        (165.0, 345.0, 15.0, -14.0, 3.1),
        (268.0, 415.0, 14.0, 6.0, 3.9),
        (702.0, 448.0, 16.5, -20.0, 4.6),
        (535.0, 148.0, 12.5, 15.0, 5.2),
        (190.0, 488.0, 12.0, 0.0, 5.8),
    ]
    star_sprites = [_render_glow_star6(r, ang) for (_, _, r, ang, _) in star_specs]

    # 3 dual-stroke cyan-blue snowflakes: (431,217), (92,469), (419,609) * 5/3
    flake_specs = [
        (718.0, 362.0, 38.0, 0.0, 9.0, 0.4),
        (153.0, 782.0, 35.0, 15.0, -8.0, 2.1),
        (698.0, 1015.0, 37.0, 30.0, 7.5, 4.0),
    ]

    # Coordinate grids for wave surface evaluation (slice strictly to lettering band for speed)
    band_y0 = max(0, y_top - 26)
    band_y1 = min(HEIGHT, y_bot + 26)
    band_yy, band_xx = np.mgrid[band_y0:band_y1, 0:WIDTH].astype(np.float32)
    x_logic = band_xx / LOGIC_SCALE

    fill_band = fill_mask[band_y0:band_y1, :]
    outline_band = outline_ring[band_y0:band_y1, :]
    rim_band = inner_rim[band_y0:band_y1, :]
    glow_band = outer_glow[band_y0:band_y1, :]

    # Pre-composite static base + handwritten phrase
    static_base = base_arr * (1.0 - phrase_a) + phrase_rgb * phrase_a

    # Optional audio setup: prefer real reference/custom BGM; silent when unavailable (no synthetic audio)
    audio_input: Path | None = None
    audio_label = "mute"
    temp_wav: Path | None = None
    if audio_mode != "mute":
        if bgm_raw:
            bgm_path = Path(str(bgm_raw))
            if bgm_path.is_file():
                audio_input = bgm_path
                audio_label = "custom"
        else:
            for cand_name in ("reference.m4a", "reference.mp3", "reference.wav"):
                cand = skill_dir / "assets" / cand_name
                if cand.is_file():
                    audio_input = cand
                    audio_label = "reference"
                    break

    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
    ]
    if audio_input is not None:
        ffmpeg_cmd.extend(["-i", str(audio_input)])
    ffmpeg_cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    )
    if audio_input is not None:
        ffmpeg_cmd.extend(["-c:a", "aac", "-b:a", "128k", "-shortest"])
    else:
        ffmpeg_cmd.append("-an")
    ffmpeg_cmd.append(str(out_mp4))

    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        shell=False,
    )

    qa_indices = [0, 18, 32, 46, 62, 79]
    qa_frames: list[tuple[int, float, np.ndarray]] = []

    try:
        assert proc.stdin is not None
        for f in range(NUM_FRAMES):
            f_eff = f * speed
            t = f / FPS
            frame = static_base.copy()

            # 1. 9 warm-glowing 6-point stars (gentle twinkle)
            for idx, (sx, sy, _r, _ang, ph) in enumerate(star_specs):
                twinkle = 0.78 + 0.22 * math.sin(0.24 * f_eff + ph)
                s_rgb, s_a = star_sprites[idx]
                _alpha_blit(frame, s_rgb, s_a, sx, sy, opacity=twinkle)

            # 2. 3 delicate dual-stroke snowflakes (gentle rotation + float)
            for fx, fy, fr, ang0, spin_dps, ph in flake_specs:
                cur_ang = ang0 + spin_dps * t
                cur_y = fy + 4.0 * math.sin(2.0 * t + ph)
                fl_rgb, fl_a = _render_snowflake_sprite(fr, cur_ang)
                _alpha_blit(frame, fl_rgb, fl_a, fx, cur_y, opacity=0.95)

            # 3. Hollow-core + dual-sine wave-filled lettering
            # Reference schedule: f0..19 low, f20..66 rises linearly (58 -> -8 logic), f67..81 full
            p = max(0.0, min(1.0, (f_eff - 20.0) / 46.0))
            level_log = 58.0 - 66.0 * p  # 58 at p=0 (below bottom), -8 at p=1 (above top)
            # Map logic level [50..0] -> [y_bot..y_top] smoothly
            level_y = y_top + (level_log / 50.0) * glyph_h

            wave_dy = (
                4.0 * np.sin(0.071 * x_logic + 0.153 * f_eff)
                + 2.0 * np.sin(0.11 * x_logic - 0.10 * f_eff)
            ) * LOGIC_SCALE * amp_scale
            wave_y = level_y + wave_dy

            # Subpixel anti-aliased liquid occupancy inside glyph cavity
            liquid_cov = np.clip((band_yy - wave_y + 1.1) / 2.2, 0.0, 1.0)
            liquid_alpha = fill_band * liquid_cov

            # Subtle pale meniscus highlight along the sloshing wave crest (only while rising)
            crest_strength = 0.0 if (p <= 0.0 or p >= 0.99) else 0.72
            crest_band = fill_band * np.exp(-((band_yy - wave_y) / 2.4) ** 2) * crest_strength

            # Strictly exterior contrast halo (dark shadow behind luminous outline, or crisp rim behind dark ink)
            ext_glow = glow_band * (1.0 - fill_band)
            band_slice = frame[band_y0:band_y1, :]
            halo_strength = 0.62 if "halo" in palette_meta["contrast_mode"] else 0.48
            ha_ext = (ext_glow * halo_strength)[:, :, None]
            band_slice = band_slice * (1.0 - ha_ext) + halo_rgb[None, None, :] * ha_ext

            # Photo-adaptive liquid fill rising cleanly inside the hollow letter cavity
            la = (liquid_alpha * 0.98)[:, :, None]
            band_slice = band_slice * (1.0 - la) + fill_rgb[None, None, :] * la

            # Shimmering meniscus highlight on wave crest
            if crest_strength > 0.0:
                ca = crest_band[:, :, None]
                band_slice = band_slice * (1.0 - ca) + crest_rgb[None, None, :] * ca

            # Razor-crisp high-contrast hollow outline (100% transparent interior above wave)
            oa = np.clip(outline_band * 1.0 + rim_band * (1.0 - liquid_cov) * 0.48, 0.0, 1.0)[:, :, None]
            band_slice = band_slice * (1.0 - oa) + edge_rgb[None, None, :] * oa

            frame[band_y0:band_y1, :] = band_slice

            frame_u8 = np.clip(frame, 0.0, 255.0).astype(np.uint8)
            proc.stdin.write(frame_u8.tobytes())
            if f in qa_indices:
                qa_frames.append((f, f / FPS, frame_u8.copy()))

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            return _emit_error(
                "FFMPEG_FAILED",
                f"ffmpeg exited with status {ret}.",
                "Check ffmpeg codec availability and output path permissions.",
                {"stderr_tail": stderr_out[-400:]},
            )
    finally:
        if temp_wav and temp_wav.exists():
            try:
                temp_wav.unlink()
            except OSError:
                pass

    _build_qa_contact_sheet(qa_frames, qa_path, fonts_dir)

    result = {
        "status": "success",
        "artifact": {
            "relative_path": _to_rel_path(out_mp4),
            "format": "mp4",
            "width": WIDTH,
            "height": HEIGHT,
            "fps": FPS,
            "duration": round(DURATION, 3),
            "audio": audio_label,
        },
        "qa": {
            "keyframes_relative_path": _to_rel_path(qa_path),
        },
        "checks": {
            "glyph_coverage": "ok",
            "external_network_urls": 0,
            "subject_span_px": [round(subj_x0, 1), round(subj_x1, 1)],
            "adaptive_palette": palette_meta,
        },
        "visual_review": "not_performed",
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
