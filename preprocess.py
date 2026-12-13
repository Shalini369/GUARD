import numpy as np
from PIL import Image, ImageOps


def prepare(image):
    im = ImageOps.exif_transpose(image).convert("RGB")
    image = ImageOps.fit(im, (380, 380), Image.Resampling.BILINEAR)
    x = np.asarray(image.crop((142,142,238,238)), dtype=np.float32).transpose(2,0,1).copy() / 255
    stats = []
    for axis in (1, 2):
        for order in (1, 2, 3):
            diff = np.abs(np.diff(x, n=order, axis=axis))
            for v in (diff, diff ** 2, diff < .005, diff < .02, diff < .05):
                stats.extend(v.mean(axis=(1, 2)))
    small = np.asarray(image.resize((160, 160), Image.Resampling.BILINEAR), dtype=np.float32)
    return small, stats


