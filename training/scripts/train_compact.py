"""Select regularization on validation only. Keep both evaluation splits separate."""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, roc_auc_score, f1_score
from sklearn.preprocessing import StandardScaler


def read_splits(cache):
    seen = set()
    groups = {key: [] for key in ('train', 'val', 'test', 'external')}
    for filename in ('data/.prepare_manifest.jsonl', 'data/extra_genimage/manifest.jsonl'):
        for row in map(json.loads, Path(filename).read_text().splitlines()):
            split, folder, _ = row['rel_path'].split('/', 2)
            label = {'real': 0, 'fake': 1, 'ai': 1}[row['label']]
            key = row['sha256_hash']
            if key in seen or split != row['split'] or folder != ('real','fake')[label]:
                raise ValueError(row)
            seen.add(key)
            groups[split].append((np.load(cache / (key+'.npy')), label))
    for name, rows in groups.items():
        x, y = map(np.array, zip(*rows))
        if set(y) != {0,1} or not np.isfinite(x).all():
            raise ValueError(name)
        yield name, (x.astype(float), y)


def main(cache):
    splits = dict(read_splits(cache))
    x, y = splits['train']
    val, truth = splits['val']
    scaler = StandardScaler().fit(x)
    best = -1
    for c in (.0001,.001,.01,.1,1):
        clf = LogisticRegression(C=c, max_iter=1000, class_weight='balanced')
        clf.fit(scaler.transform(x), y)
        auc = roc_auc_score(truth, clf.decision_function(scaler.transform(val)))
        if auc > best:
            best = auc
            weights = clf.coef_[0] / scaler.scale_
            bias = clf.intercept_[0] - weights @ scaler.mean_
            chosen = c
    out = Path('checkpoints/compact')
    out.mkdir(parents=True, exist_ok=True)
    np.savez(out/'head.npz', weights=weights, bias=bias)
    params = np.load(out/'head.npz')
    report = {'C':chosen, 'threshold':0.5, 'train_real_fake':np.bincount(y).tolist()}
    for name in ('val', 'test', 'external'):
        x, y = splits[name]
        scores = expit(x @ params['weights'] + params['bias'])
        pred = scores >= .5
        report[name] = dict(auc=roc_auc_score(y, scores), accuracy=np.mean(y==pred),
                            f1=f1_score(y, pred), real_fake=confusion_matrix(y,pred).tolist())
    result = json.dumps(report, allow_nan=False, indent=2)
    (out/'metrics.json').write_text(result)
    print(result)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
