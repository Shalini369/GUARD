# GUARD CPU experiment

This candidate is separate from the dual-stream model and the Streamlit/API path.
It freezes TorchVision's ImageNet MobileNetV3 Small V1 and fits a logistic classifier
on the resulting 576 features and 90 central pixel difference statistics. Scores
are uncalibrated. The fixed classification threshold is 0.5.

Run from the repository root with Python 3.12, CPU Torch 2.8.0, TorchVision 0.23.0,
NumPy, SciPy, Pillow and scikit-learn. Use an empty feature cache when changing
the encoder or image preprocessing.

```sh
export TORCH_HOME="$PWD/.torch-training"
python scripts/extra_genimage.py
python -m scripts.compact_features data/.prepare_manifest.jsonl .feature-cache
python -m scripts.compact_features data/extra_genimage/manifest.jsonl .feature-cache
python -m scripts.train_compact .feature-cache
cp "$TORCH_HOME/hub/checkpoints/mobilenet_v3_small-047dcff4.pth" checkpoints/compact/encoder.pth
python -m scripts.predict_compact path/to/photo.jpg
```

The last command uses only local weights. The head, encoder and results live in
checkpoints/compact. Keep training images and cache files out of deployment builds.
The original checkpoint is never overwritten by these commands.

## Data and evaluation

The original manifest supplies train, validation and test. Extra samples come from
[TheKernel01/Tiny-GenImage](https://huggingface.co/datasets/TheKernel01/Tiny-GenImage)
under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
Use for noncommercial research and check original source rights before distribution.
Images from the dataset viewer are center-cropped, resized to 380 square and
JPEG encoded. Rows 6000–6099 and 6200–6599 augment training and 6100–6199 form a supplemental
check. The script rejects perceptual hashes within five bits of an existing
manifest entry. Source revision, labels and hashes are in the supplemental manifest.

Regularization is selected by validation ROC-AUC. The metrics file lists confusion
matrices with actual rows and predicted columns, real first. The extra check shares
a source with training. Neither evaluation demonstrates performance on arbitrary
phone photos, unseen generators or video deepfakes.


## Reproducing the training experiment

The scripts here are optional. To reproduce, check out https://github.com/Shalini369/GUARD-PBL at the commit in source-revision.txt. Copy these scripts into the checkout's scripts folder. Copy preprocess.py from the application into compact_api/preprocess.py in that checkout. Use the source repository's original data directory. The two manifests here are reference metadata, not the images. The supplemental preparation script fetches public images from Hugging Face, subject to availability. Use the commands above, then run python -m scripts.export_compact and python -m scripts.package_compact .feature-cache with ONNX installed. Use a separate checkout to avoid overwriting the bundled detector.

The binary evaluation in metrics.json used 0.50. The web interface deliberately reports uncertain for scores strictly between 0.40 and 0.60. The detector was trained on images only. Supplemental test data overlaps training in source distribution. No video accuracy or universal authenticity guarantee is implied.
