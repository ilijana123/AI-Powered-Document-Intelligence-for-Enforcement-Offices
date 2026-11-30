"""Scan degradation tiers (Phase 1): turn a clean PDF into an image-only 'scan' PDF.

  clean  vector PDF with a text layer (no degradation)
  light  150 dpi, slight skew, mild blur, JPEG q70
  heavy  100 dpi, strong skew, blur, noise and speckle, uneven lighting, low contrast,
         an ink stamp and handwriting-like marks over the text, JPEG q35

Tier parameters are deliberately simple and seeded; tune them against real scans once available.
"""
from __future__ import annotations

import io
import math
import random

import pymupdf as fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from .render import find_font

TIERS = ("clean", "light", "heavy")


def _scribbles(img: Image.Image, rng: random.Random) -> None:
    w, h = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    for _ in range(rng.randint(2, 4)):
        x, y = rng.uniform(0.1, 0.8) * w, rng.uniform(0.1, 0.9) * h
        pts, ang = [(x, y)], rng.uniform(-0.4, 0.4)
        for _ in range(rng.randint(12, 30)):
            ang += rng.uniform(-0.6, 0.6)
            x += math.cos(ang) * w * 0.012
            y += math.sin(ang) * w * 0.012 + rng.uniform(-2, 2)
            pts.append((x, y))
        draw.line(pts, fill=(20, 30, 120, 190), width=max(2, w // 400), joint="curve")


def _stamp(img: Image.Image, rng: random.Random) -> None:
    w, h = img.size
    r = int(w * rng.uniform(0.09, 0.13))
    layer = Image.new("RGBA", (2 * r + 8, 2 * r + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    ink = (30, 50, 170, 150)
    lw = max(2, r // 18)
    d.ellipse((4, 4, 2 * r + 4, 2 * r + 4), outline=ink, width=lw)
    d.ellipse((4 + r // 6, 4 + r // 6, 2 * r + 4 - r // 6, 2 * r + 4 - r // 6), outline=ink, width=max(1, lw // 2))
    font = ImageFont.truetype(find_font(bold=True), max(10, r // 4))
    for i, text in enumerate(("ИЗВРШИТЕЛ", "СКОПЈЕ")):
        tw = d.textlength(text, font=font)
        d.text((r + 4 - tw / 2, r - r // 4 + i * r // 2.5), text, font=font, fill=ink)
    layer = layer.rotate(rng.uniform(-30, 30), expand=True, resample=Image.BICUBIC)
    img.paste(layer, (int(rng.uniform(0.35, 0.8) * w), int(rng.uniform(0.45, 0.85) * h)), layer)


def _noise(img: Image.Image, rng: random.Random, sigma: float, speckle: int) -> Image.Image:
    nrng = np.random.default_rng(rng.getrandbits(32))
    a = np.asarray(img).astype(np.float32)
    a += nrng.normal(0, sigma, a.shape[:2])[..., None]
    h, w = a.shape[:2]
    ys, xs = nrng.integers(0, h, speckle), nrng.integers(0, w, speckle)
    a[ys, xs] = nrng.choice([0, 255], speckle)[:, None]
    # uneven lighting: a diagonal gradient plus a vignette
    gy, gx = np.mgrid[0:h, 0:w]
    shade = 1 - 0.18 * (gx / w * rng.uniform(0.3, 1) + gy / h * rng.uniform(0.3, 1)) / 2
    a *= shade[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def _degrade_image(img: Image.Image, tier: str, rng: random.Random) -> Image.Image:
    if tier == "light":
        angle, blur = rng.uniform(-1.2, 1.2), 0.5
    else:
        angle = rng.choice((-1, 1)) * rng.uniform(1.5, 3.5)
        blur = rng.uniform(0.9, 1.4)
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=(236, 236, 232))
    if tier == "heavy":
        _stamp(img, rng)
        _scribbles(img, rng)
    img = img.filter(ImageFilter.GaussianBlur(blur))
    if tier == "heavy":
        img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.65, 0.8))
        img = _noise(img, rng, sigma=16, speckle=int(img.width * img.height * 0.0008))
    else:
        img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.94, 1.0))
    return img


def degrade_pdf(pdf: bytes, tier: str, seed: int) -> bytes:
    """Return the PDF for a tier. 'clean' returns the input; others return an image-only PDF."""
    if tier == "clean":
        return pdf
    dpi, quality = (150, 70) if tier == "light" else (100, 35)
    rng = random.Random(seed)
    src, out = fitz.open(stream=pdf, filetype="pdf"), fitz.open()
    for page in src:
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        buf = io.BytesIO()
        _degrade_image(img, tier, rng).save(buf, "JPEG", quality=quality)
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=buf.getvalue())
    data = out.tobytes(deflate=True)
    src.close()
    out.close()
    return data
