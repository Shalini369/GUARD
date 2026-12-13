"""Package the fitted head and reference mean from training examples only."""
import json
from pathlib import Path
import sys
import numpy as np
from scripts.train_compact import read_splits

x,y = dict(read_splits(Path(sys.argv[1])))['train']
with np.load('checkpoints/compact/head.npz') as params:
    np.savez('compact_api/classifier.npz', weights=params['weights'],bias=params['bias'],
             center=x.mean(0), count=len(y),version='Compact-'+str(len(y)))
