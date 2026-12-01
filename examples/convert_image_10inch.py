#!/usr/bin/env python3
"""Same output format as convert_image_10inch.py / convert_image_10inch_eink.py,
but using a standalone pure-Python Stucki (serpentine) error-diffusion
dither (see stucki_dither.py) instead of ImageMagick or libEink_Spectra6_render
-- that library cannot be bundled into tools/sdk for licensing reasons."""

import sys
import os
from pathlib import Path
from PIL import Image

from stucki_dither import (
    stucki_dither_quantize, nearest_color_quantize, apply_gamma,
    normalize_black_point, boost_saturation, is_flat_color_image,
)


WIDTH = 1600
HEIGHT = 1200

# Fraction of each pixel's quantization error that gets propagated to its
# neighbors (1.0 = full/published Stucki weights). Lowered from 1.0 to
# reduce the visibly "grainy"/blotchy dot pattern that full-strength error
# diffusion produces on a palette this small (9 colors) -- same idea as
# ImageMagick's `dither:diffusion-amount`. Tune to taste.
DIFFUSION_STRENGTH = 0.75

# < 1.0 brightens the image before quantization (see apply_gamma's
# docstring -- this palette has no gray tones, so output otherwise looks
# darker than the source). Tune to taste.
GAMMA = 0.68

# `low_percentile` for normalize_black_point -- see its docstring. Cancels
# a camera/JPEG channel black-point offset (e.g. shadows whose R never
# quite reaches 0) that would otherwise get matched to a bright saturated
# palette color instead of BLACK. Tune to taste.
BLACK_POINT_PERCENTILE = 0.5
BLACK_POINT_FADE_TO = 150

# See boost_saturation's docstring. Pushes pale/low-chroma colors (e.g. a
# sky-blue building wall) decisively toward their real hue instead of
# washing out toward WHITE or landing on an unrelated hue like DARK_GREEN.
# Tune to taste; > 1.5 risks oversaturating already-correct midtones.
SATURATION_BOOST = 1.5

# Palette order IS the final nibble value for each color -- there is no
# separate index-remap step needed, unlike convert_image_10inch.py's
# EPD_COLORS + COLOR_TO_INDEX two-step lookup.
#
# These RGB values are NOT the naive pure-sRGB primaries (e.g. BLUE =
# (0,0,255)) used by earlier versions of this script -- they're each
# color's actual appearance, measured empirically by rendering a solid
# swatch through libEink_Spectra6_render_v2.1.2's own CLI sample tool
# (Spectra6_render_sample, MODE_SIMULATION / -m 3) and reading back the
# resulting pixel color, using the 9-color LUT that ships with it
# (Spectra6_Render_LUT_9color_Default_v1.bin). This only observes the
# licensed tool's own output for a few test images; it doesn't use the
# library in this SDK, read any of its internal data, or reproduce any of
# E Ink's written documentation. Real Spectra6 ink is much less saturated
# than pure sRGB primaries (confirmed independently by E Ink's own public
# optical-characteristics spec sheet, which was not used to derive these
# numbers), which is why nearest-color matching against pure primaries
# systematically washed out real photos toward WHITE/BLACK or down
# unrelated hues -- these measured values fix that at the source, mostly
# without needing stucki_dither.py's 2-/3-color blend fallback at all.
PALETTE = [
    (0, 0, 0),        # 0: BLACK
    (255, 255, 0),    # 1: YELLOW
    (155, 0, 0),      # 2: RED
    (193, 21, 0),     # 3: ORANGE
    (0, 45, 161),     # 4: BLUE
    (10, 68, 20),     # 5: GREEN
    (0, 65, 86),      # 6: CYAN
    (0, 48, 21),      # 7: DARK_GREEN
    (255, 255, 255),  # 8: WHITE
]


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 convert_image_10inch.py input.jpg output.s6")
        sys.exit(1)

    input_image = Path(sys.argv[1])
    output_image = Path(sys.argv[2])

    if not input_image.exists():
        print("Input file not found.")
        sys.exit(1)

    try:
        img = Image.open(input_image).convert("RGB")
        w, h = img.size

        if w < h:
            img = img.transpose(Image.ROTATE_270)  # IM "-rotate 90" (clockwise) relative

        # Flatness is checked before resizing, and if flat, resized with
        # NEAREST instead of the default resample filter -- see
        # convert_image_7.3inch_stucki.py's comment on this same pattern
        # for why (bicubic blurs a flat graphic's crisp vector-art
        # antialiasing into a much wider, many-colored "muddy" edge band).
        if is_flat_color_image(img):
            # Flat-color art (logo/vector graphic/UI mockup): skip the
            # photo-specific corrections below (black-point/gamma/
            # saturation are all aimed at camera artifacts a flat graphic
            # doesn't have) and use plain nearest-color matching -- see
            # is_flat_color_image's docstring for why Stucki dithering
            # itself is the wrong tool for this kind of source image.
            img = img.resize((WIDTH, HEIGHT), Image.NEAREST)
            indices = nearest_color_quantize(img, PALETTE)
        else:
            img = img.resize((WIDTH, HEIGHT))           # IM "-resize WxH!" (force, ignore aspect)
            img = normalize_black_point(img, low_percentile=BLACK_POINT_PERCENTILE, fade_to=BLACK_POINT_FADE_TO)
            img = apply_gamma(img, GAMMA)
            img = boost_saturation(img, SATURATION_BOOST)
            indices = stucki_dither_quantize(img, PALETTE, diffusion_strength=DIFFUSION_STRENGTH)

        output = bytearray((WIDTH * HEIGHT + 1) // 2)
        for pixel_index, index_value in enumerate(indices):
            byte_pos = pixel_index // 2
            if (pixel_index & 1) == 0:
                output[byte_pos] = index_value << 4
            else:
                output[byte_pos] |= index_value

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
