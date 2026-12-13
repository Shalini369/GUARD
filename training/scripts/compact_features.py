"""Frozen ImageNet features and local pixel residuals for CPU training."""
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from compact_api.preprocess import prepare
from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights


def encoder():
    net = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.IMAGENET1K_V1)
    net.classifier = torch.nn.Identity()
    return net.eval().to(memory_format=torch.channels_last)


@torch.inference_mode()
def features(net, batch):
    images, stats = zip(*batch)
    x = torch.from_numpy(np.stack(images)) / 255
    x = (x - torch.tensor([.485,.456,.406])) / torch.tensor([.229,.224,.225])
    return np.column_stack((net(x.permute(0,3,1,2)).numpy(), stats)).astype('float32')


def extract(manifest, cache):
    torch.set_num_threads(2)
    rows = list(map(json.loads, manifest.read_text().splitlines()))
    net = encoder()
    cache.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(rows), 32):
        batch, paths = [], []
        for row in rows[i:i+32]:
            path = manifest.parent / row['rel_path']
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != row['sha256_hash']:
                raise ValueError(path)
            target = cache / (digest + '.npy')
            if not target.exists():
                with Image.open(path) as image:
                    batch.append(prepare(image))
                paths.append(target)
        if batch:
            for path, vector in zip(paths, features(net, batch)):
                np.save(path, vector)
        if i % 128 == 0:
            print(i + len(rows[i:i+32]), len(rows), flush=True)


if __name__ == '__main__':
    import sys
    extract(Path(sys.argv[1]), Path(sys.argv[2]))
