"""Draw the setup wizard pictures (BMP) from the VISION AI and SRM Trichy logos.

Run by build_windows.sh:  python installer/make_art.py <static dir> <output dir>
Needs Pillow and CairoSVG (build machine only, not shipped).
"""

import io
import sys
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw

BLUE = (41, 98, 174)
WHITE = (255, 255, 255)


def svg(path: Path, **size) -> Image.Image:
    return Image.open(io.BytesIO(cairosvg.svg2png(url=str(path), **size))).convert("RGBA")


def main(static: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    srm = Image.open(static / "srm-trichy-logo.png").convert("RGBA")

    # Welcome / finish page: 164 x 314, brand blue with the SRM logo and the VISION AI mark.
    side = Image.new("RGB", (164, 314), BLUE)
    logo = srm.copy()
    logo.thumbnail((140, 80))
    side.paste(logo, ((164 - logo.width) // 2, 26), logo)
    mark = svg(static / "vision-ai-mark.svg", output_width=88, output_height=88)
    side.paste(mark, ((164 - 88) // 2, 150), mark)
    draw = ImageDraw.Draw(side)
    draw.line([(30, 128), (134, 128)], fill=(120, 160, 215), width=1)
    side.save(out / "wizard.bmp")

    # Header strip on the other pages: 150 x 57, white with the VISION AI logo.
    head = Image.new("RGB", (150, 57), WHITE)
    word = svg(static / "vision-ai-logo.svg", output_height=40)
    word.thumbnail((142, 40))
    head.paste(word, ((150 - word.width) // 2, (57 - word.height) // 2), word)
    head.save(out / "header.bmp")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
