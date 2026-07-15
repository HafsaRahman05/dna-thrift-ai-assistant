"""
Generates simple synthetic "shoe photo" JPEGs into data/sample_images/ so the
project has test fixtures without needing to ship real copyrighted product
photography. Each image includes a drawn size tag so the OCR pipeline
(ocr_provider=tesseract) has something real to attempt to read; the heuristic
OCR/vision providers do not depend on these images being photorealistic.

Run from the project root:
    python scripts/generate_sample_images.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "sample_images"


def _make_image(filename: str, label: str, tag_text: str, base_color: tuple[int, int, int]) -> None:
    img = Image.new("RGB", (600, 400), color=base_color)
    draw = ImageDraw.Draw(img)

    # A crude "shoe" silhouette so the file isn't just a blank rectangle.
    draw.ellipse((80, 220, 480, 340), fill=(245, 245, 245), outline=(20, 20, 20), width=4)
    draw.polygon([(80, 260), (480, 230), (500, 300), (60, 320)], fill=(230, 230, 230), outline=(20, 20, 20))

    draw.text((30, 20), label, fill=(0, 0, 0))
    # Simulated inner-sole size tag, high-contrast for OCR.
    draw.rectangle((400, 40, 580, 90), fill=(255, 255, 255), outline=(0, 0, 0), width=2)
    draw.text((410, 55), tag_text, fill=(0, 0, 0))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    img.save(OUT_DIR / filename, "JPEG", quality=90)
    print(f"Wrote {OUT_DIR / filename}")


def main() -> None:
    _make_image("sample_shoe_1.jpg", "DNA Thrift sample: Adidas Samba", "US 8", (200, 220, 235))
    _make_image("sample_shoe_2.jpg", "DNA Thrift sample: Nike Air Jordan 1", "US 10", (235, 220, 200))
    _make_image("sample_shoe_3_blurry_tag.jpg", "DNA Thrift sample: unclear tag", "", (210, 210, 210))


if __name__ == "__main__":
    main()
