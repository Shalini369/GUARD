"""Download a reproducible Tiny-GenImage sample for noncommercial experiments."""
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from PIL import Image, ImageOps
from scipy.fft import dctn

ROOT = Path('data/extra_genimage')
REV = '89c4fe9efd0ebc7ce5c7641ef57d578ccd639c69'
SOURCE = 'TheKernel01/Tiny-GenImage'


def fetch(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=25) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise


def download(entry):
    idx, row = entry['row_idx'], entry['row']
    url = row['image']['src']
    if not url.startswith(f'https://datasets-server.huggingface.co/cached-assets/{SOURCE}/--/{REV}/'):
        raise ValueError('Review dataset revision')
    label = ['real','fake'][row['label']]
    if (row['generator'] == 0) != (label == 'real'):
        raise ValueError(idx)
    split = 'train' if idx < 6100 or idx >= 6200 else 'external'
    rel = f'{split}/{label}/{idx}.jpg'
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with Image.open(io.BytesIO(fetch(url))) as im:
            image = ImageOps.fit(im.convert('RGB'), (380,380), Image.Resampling.BILINEAR)
            image.save(path, quality=95)
    with Image.open(path) as image:
        pixels = np.asarray(image.convert('L').resize((32,32), Image.Resampling.LANCZOS))
    low = dctn(pixels.astype(float))[:8,:8]
    ph = np.packbits(low > np.median(low)).tobytes().hex()
    return dict(rel_path=rel, label=label, split=split, source_dataset=SOURCE,
                revision=REV, generator=row['generator'], phash=ph,
                sha256_hash=hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == '__main__':
    seen = [int(json.loads(line)['phash'],16) for line in Path('data/.prepare_manifest.jsonl').read_text().splitlines()]
    kept = []
    for offset in range(6000, 6600, 100):
        data = json.loads(fetch(f'https://datasets-server.huggingface.co/rows?dataset=TheKernel01%2FTiny-GenImage&config=default&split=train&offset={offset}&length=100'))
        assert data['features'][1]['type']['names'] == ['real','fake']
        with ThreadPoolExecutor(6) as pool:
            for row in pool.map(download, data['rows']):
                h = int(row['phash'], 16)
                if all((h ^ other).bit_count() > 5 for other in seen):
                    kept.append(row)
                    seen.append(h)
    (ROOT/'manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in kept))
    print(len(kept))
