"""Offline candidate scoring, separate from the production API."""
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from PIL import Image
from scipy.special import expit
from torchvision.models import mobilenet_v3_small

from scripts.compact_features import features, prepare


class CompactDetector:
    def __init__(self, directory=Path('checkpoints/compact')):
        self.net = mobilenet_v3_small(weights=None)
        self.net.load_state_dict(torch.load(directory / 'encoder.pth', map_location='cpu',
                                            weights_only=True))
        self.net.classifier = torch.nn.Identity()
        self.net.eval().to(memory_format=torch.channels_last)
        with np.load(directory / 'head.npz') as head:
            self.weights = head['weights']
            self.bias = head['bias'].item()

    def score(self, image):
        vector = features(self.net, [prepare(image)])[0]
        return float(expit(vector @ self.weights + self.bias))


if __name__ == '__main__':
    torch.set_num_threads(2)
    detector = CompactDetector()
    for filename in sys.argv[1:]:
        start = perf_counter()
        with Image.open(filename) as image:
            score = detector.score(image)
        print(filename, 'fake' if score >= .5 else 'real', score, perf_counter()-start)
