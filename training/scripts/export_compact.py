"""Export spatial activations and save the centered classifier."""
from pathlib import Path
import torch
import numpy as np
from torchvision.models import mobilenet_v3_small

root = Path('checkpoints/compact')
torch.set_num_threads(2)
model = mobilenet_v3_small(weights=None)
model.load_state_dict(torch.load(root/'encoder.pth', weights_only=True, map_location='cpu'))
torch.onnx.export(model.features.eval(), torch.zeros(1,3,160,160),
                  'compact_api/features.onnx', opset_version=17, dynamo=False)
