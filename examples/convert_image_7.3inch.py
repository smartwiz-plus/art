#!/usr/bin/env python3
"""7.3inch (SA073, 6-color) equivalent of convert_image_10inch_stucki.py: same
output format as convert_image.py / convert_png2spectra6.py / convert_image_7.3inch_eink.py
(2px/byte, each nibble a native Spectra6 color code), but using a standalone
pure-Python Stucki (serpentine) error-diffusion dither (see stucki_dither.py)
instead of ImageMagick or libEink_Spectra6_render -- that library cannot be
bundled into tools/sdk for licensing reasons."""

import sys
import os
from pathlib import Path
from PIL import Image

from stucki_dither import (
    stucki_dither_quantize, nearest_color_quantize, apply_gamma,
    normalize_black_point, boost_saturation, is_flat_color_image,
)


WIDTH = 800
HEIGHT = 480

# See convert_image_10inch_stucki.py -- lowered from 1.0 to reduce the
# visibly "grainy"/blotchy dot pattern from full-strength error diffusion.
#
# Lowered further than the 10inch/9-color palette's 0.75 (this constant is
# independent of that one -- not shared, despite the similar name) because
# this palette only has 6 colors (no ORANGE/CYAN/DARK_GREEN to fall back
# on), so the same source noise/gradient gets propagated through many more
# neighboring pixels before enough error has accumulated to flip a
# decision -- visibly worse, persistent speckle in nominally flat/smooth
# regions (a white studio background measured with visible salt-and-pepper
# dots at 0.75, completely clean at 0.35; a painterly dog-fur photo's
# blotchy noise also dropped sharply). Verified on two test photos
# (IMG_0095.JPG, tools/sdk/1_org.png) that lowering this far doesn't
# visibly cost gradient/shading fidelity on this 6-color palette -- the
# 10inch palette's extra colors make smoother gradation on its own 0.75
# setting, so that constant wasn't retested or changed.
DIFFUSION_STRENGTH = 0.35

# Overrides stucki_dither.py's MIN_SINGLE_DIST_FOR_BLEND (2500, tuned for
# the 10inch/9-color palette) -- see stucki_dither_quantize's docstring on
# this parameter for why a palette without a dedicated ORANGE/brown ink
# needs a lower gate: at 2500, a golden-brown dog's fur (tools/sdk/
# 1_org.png) measured single-best-match distances to RED mostly well
# under that gate across its ENTIRE brightness range (a dark shadow brown
# and a bright sunlit brown both just matched solid RED, no blending),
# collapsing visibly different shades into one flat color. Lowering this
# to 1000 lets RED+YELLOW blending kick in for the lighter end of that
# range, visibly restoring a highlight/shadow gradient across the fur --
# verified not to introduce new speckle in this photo's other flat areas
# (background, toy) at this value; much lower (e.g. 400) started doing
# that.
MIN_SINGLE_DIST_FOR_BLEND = 1000.0

# < 1.0 brightens the image before quantization (see
# convert_image_10inch_stucki.py / apply_gamma's docstring). Tune to taste.
GAMMA = 0.68

# See convert_image_10inch_stucki.py / normalize_black_point's docstring.
BLACK_POINT_PERCENTILE = 0.5
BLACK_POINT_FADE_TO = 150

# See convert_image_10inch_stucki.py / boost_saturation's docstring.
SATURATION_BOOST = 1.5

# Code 4 is unused/reserved on this panel, so (unlike the 10inch palette,
# whose codes are contiguous 0..8) palette list position and device color
# code are kept as two separate, same-order lists rather than one.
#
# These RGB values are each color's actual appearance, measured
# empirically by rendering a solid swatch through
# libEink_Spectra6_render_v2.1.2's own CLI sample tool (Spectra6_render_sample,
# MODE_SIMULATION / -m 3) and reading back the resulting pixel color,
# using the 6-color LUT that ships with it
# (Spectra6_Render_LUT_6color_Default_v2.bin) -- see
# convert_image_10inch_stucki.py's PALETTE comment for why (real Spectra6
# ink is much less saturated than pure sRGB primaries).
PALETTE_RGB = [
    (0, 0, 0),        # BLACK
    (255, 255, 255),  # WHITE
    (255, 255, 0),    # YELLOW
    (134, 0, 0),      # RED
    (0, 28, 138),     # BLUE
    (20, 93, 20),     # GREEN
]
PALETTE_CODE = [0, 1, 2, 3, 5, 6]


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 convert_image_7.3inch.py input.jpg output.raw")
        sys.exit(1)

    input_image = Path(sys.argv[1])
    output_image = Path(sys.argv[2])

    if not input_image.exists():
        print("Input file not found.")
        sys.exit(1)

    try:
        img = Image.open(input_image).convert("RGB")

        # Flatness is checked on the ORIGINAL (pre-resize) image, and if
        # flat, resized with NEAREST instead of the default resample
        # filter (bicubic) -- bicubic blurs a flat graphic's normally
        # crisp ~1-2px vector-art antialiasing into a much wider band
        # (measured: 6-8px) of many unique in-between colors, each of
        # which then gets independently nearest-color-matched, producing
        # a ragged, multi-color "muddy" edge around every shape instead of
        # a clean boundary. NEAREST can't blur anything in, so the
        # original's antialiasing band (already just a couple of pixels)
        # survives basically unchanged, and resolves to a clean couple-
        # pixel edge after quantization instead. A photo still wants the
        # smoother default filter (its content has no "intended" hard
        # edges to preserve, and NEAREST would alias it badly), so this
        # only applies on the flat-image branch.
        if is_flat_color_image(img):
            # See convert_image_10inch_stucki.py's is_flat_color_image comment.
            img = img.resize((WIDTH, HEIGHT), Image.NEAREST)
            indices = nearest_color_quantize(img, PALETTE_RGB)
        else:
            img = img.resize((WIDTH, HEIGHT))  # force exact size, same as IM "-resize WxH!"
            img = normalize_black_point(img, low_percentile=BLACK_POINT_PERCENTILE, fade_to=BLACK_POINT_FADE_TO)
            img = apply_gamma(img, GAMMA)
            img = boost_saturation(img, SATURATION_BOOST)
            indices = stucki_dither_quantize(img, PALETTE_RGB, diffusion_strength=DIFFUSION_STRENGTH,
                                              min_single_dist_for_blend=MIN_SINGLE_DIST_FOR_BLEND)

        output = bytearray((WIDTH * HEIGHT + 1) // 2)
        for pixel_index, palette_index in enumerate(indices):
            code = PALETTE_CODE[palette_index]
            byte_pos = pixel_index // 2
            if (pixel_index & 1) == 0:
                output[byte_pos] = code << 4
            else:
                output[byte_pos] |= code

        with open(output_image, "wb") as f:
            f.write(output)
            f.flush()
            os.fsync(f.fileno())

        print("{\"result\": true, \"message\": \"Image converted successfully\"}")
    except Exception as e:
        print(f"{{\"result\": false, \"message\": \"{e}\"}}")
        sys.exit(1)

if __name__ == "__main__":
    main()
