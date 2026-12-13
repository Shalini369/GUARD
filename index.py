"""Stateless CPU inference. Optional local diagnostics are memory-only."""
import io
import math
import os
import secrets
import time
from collections import deque, OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, UploadFile, HTTPException, Query, Response
from PIL import Image, ImageOps
if __package__:
    from .preprocess import prepare
else:
    from preprocess import prepare

ROOT = Path(__file__).parent
LOCAL = os.getenv("GUARD_LOCAL_PREVIEW") == "1"
if LOCAL:
    import cv2
    cv2.setNumThreads(1)
    cascade = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"

options = ort.SessionOptions()
options.intra_op_num_threads = 2
session = ort.InferenceSession(str(ROOT/'features.onnx'), options, providers=['CPUExecutionProvider'])
with np.load(ROOT/'classifier.npz') as model:
    weights, bias, center = model['weights'], model['bias'].item(), model['center']
    version, count = str(model['version']), int(model['count'])
app = FastAPI(title="GUARD Compact")
history = deque(maxlen=100)
artifacts = OrderedDict()
lock = Lock()


@app.get("/api/v1/health")
def health():
    return dict(model_loaded=True, model_version=version, active_provider=session.get_providers()[0],
                optimal_threshold=.5, storage_backend="memory" if LOCAL else "none",
                face_crop_available=LOCAL, calibrated=False)


def sigmoid(x):
    return 1 / (1 + math.exp(-max(-700, min(700, float(x)))))


def infer(image):
    small, stats = prepare(image)
    x = (small/255 - np.float32([.485,.456,.406])) / np.float32([.229,.224,.225])
    maps = session.run(None, {session.get_inputs()[0].name:x.transpose(2,0,1)[None]})[0][0]
    vector = np.concatenate([maps.mean((1,2)),np.float32(stats)])
    score = sigmoid(vector @ weights + bias)
    parts = (vector - center) * weights
    n = len(maps)
    alpha = float(abs(parts[:n]).sum() / max(1e-12, abs(parts).sum()))
    breakdown = {}
    for key, group in [('spatial',parts[:n]), ('frequency',parts[n:])]:
        logit = float(group.sum() + center @ weights + bias)
        prob = sigmoid(logit)
        breakdown.update({key+'_logit':logit, key+'_prob':prob,
                          key+'_confidence':max(prob,1-prob)})
    return score, alpha, breakdown, np.einsum('i,ijk->jk',weights[:n],maps)


def visualize(image, activation):
    crop = ImageOps.fit(image,(380,380),Image.Resampling.BILINEAR)
    fft = np.log1p(abs(np.fft.fftshift(np.fft.fft2(np.asarray(crop.convert('L'))))))
    def scale(x):
        return np.uint8(255*(x-x.min()) / max(float(np.ptp(x)),1e-8))
    heat = cv2.applyColorMap(cv2.resize(scale(activation),(380,380)),cv2.COLORMAP_JET)
    overlay = Image.blend(crop, Image.fromarray(heat[:,:,::-1]),.45)
    urls = {}
    for key, im in [('aligned_image',crop),('fft_plot',Image.fromarray(scale(fft))),('heatmap',overlay)]:
        buf = io.BytesIO()
        im.save(buf,format='PNG')
        token = secrets.token_hex(16)
        with lock:
            artifacts[token] = (time.monotonic(),buf.getvalue())
            if len(artifacts)>30:
                artifacts.popitem(last=False)
        urls[key+'_url'] = '/artifacts/'+token
    return urls


@app.get('/artifacts/{token}')
def artifact(token:str):
    with lock:
        item = artifacts.pop(token,None)
    if not item or time.monotonic()-item[0]>120:
        raise HTTPException(404)
    return Response(item[1],media_type='image/png',headers={'Cache-Control':'no-store'})


@app.post('/api/v1/predict')
def predict(file:UploadFile, threshold:float=Query(.5,ge=.05,le=.95), enable_face_crop:bool=False):
    start = time.perf_counter()
    if file.size and file.size > 25*1024**2:
        raise HTTPException(413,'Image too large')
    try:
        with Image.open(file.file,formats=['JPEG','PNG','WEBP','BMP']) as im:
            if im.width*im.height > 20000000 or min(im.size)<32:
                raise HTTPException(422,'Use at least 32 pixels per side and at most 20 megapixels')
            image = ImageOps.exif_transpose(im).convert('RGB')
    except (OSError,ValueError,Image.DecompressionBombError) as exc:
        raise HTTPException(422,'Invalid image') from exc
    bbox = None
    if enable_face_crop and LOCAL:
        thumb = image.copy()
        thumb.thumbnail((720,720))
        faces = cv2.CascadeClassifier(cascade).detectMultiScale(np.asarray(thumb.convert('L')),1.15,6)
        if len(faces):
            factor = image.width/thumb.width
            bbox = [round(v*factor) for v in max(faces,key=lambda b:b[2]*b[3])]
            x,y,w,h = bbox
            image = image.crop((max(0,x-w//4),max(0,y-h//4),min(image.width,x+w+w//4),min(image.height,y+h+h//4)))
    score,alpha,parts,activation = infer(image)
    fake = score>=threshold
    confidence = score if fake else 1-score
    urls = visualize(image,activation) if LOCAL else {}
    ms = (time.perf_counter()-start)*1000
    if LOCAL:
        with lock:
            idx = history[0]['id']+1 if history else 1
            history.appendleft(dict(id=idx, original_filename='Scan '+str(idx),
                predicted_label='AI' if fake else 'Real',confidence_score=confidence,
                alpha_gate_mean=alpha,inference_time_ms=ms,model_version=version,
                created_at=datetime.now(timezone.utc).isoformat()))
    return dict(is_fake=fake,fake_probability=score,confidence=confidence,threshold=threshold,
        spatial_gating_ratio=alpha,frequency_gating_ratio=1-alpha,alpha_weight=alpha,
        stream_breakdown=parts,inference_ms=ms,model_version=version,face_detected=bool(bbox),
        face_bbox=bbox,calibrated=False,**urls)


@app.get('/api/v1/history')
def recent(offset:int=0,limit:int=10):
    with lock:
        return dict(items=list(history)[offset:offset+limit],total=len(history))


@app.get('/api/v1/stats')
def stats():
    with lock:
        return dict(total_dataset_images=count,total_predictions=history[0]['id'] if history else 0)


@app.get('/api/v1/analytics/fusion')
def analytics():
    times = [r['inference_time_ms'] for r in recent(0,100)['items']]
    return dict(drift_alerts=[dict(code='Compact',message='Feature contributions only. Adaptive gate monitoring is unavailable.')],
                batching_efficiency=dict(avg_batch_size=1,p50_latency_ms=float(np.median(times)) if times else 0,
                p95_latency_ms=float(np.percentile(times,95)) if times else 0))

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from typing import Literal
from pydantic import BaseModel, Field
if __package__:
    from .links import resolve
    from .samples import analyze
else:
    from links import resolve
    from samples import analyze


class PublicLink(BaseModel):
    url: str = Field(max_length=4096)
    kind: Literal['image','video']


@app.post('/api/media')
def media(link: PublicLink):
    try:
        body, mime = resolve(link.url.strip(),link.kind)
    except Exception as exc:
        msg = str(exc) if type(exc) is ValueError and len(str(exc))<125 else 'Cannot read this site. Try a direct media link or upload the file.'
        raise HTTPException(422,msg) from exc
    if mime not in {'image/jpeg','image/png','image/webp','image/bmp','video/mp4','video/webm','video/quicktime','video/ogg'}:
        raise HTTPException(422,'Unsupported format. Try JPEG, PNG, MP4 or WebM.')
    try:
        return {"frames": analyze(body, link.kind, infer)}
    except Exception as exc:
        raise HTTPException(422, "Cannot decode this link. Try a smaller file or upload a short clip.") from exc


@app.get('/')
def home():
    return FileResponse(ROOT/'web/index.html',headers={'Cache-Control':'no-cache'})


app.mount('/web', StaticFiles(directory=ROOT/'web'))

# The authenticated cloud preview may reject HTTP file uploads. Only that
# preview uses this same-origin alternative. Normal deployments use HTTPS POST.
if os.getenv('GUARD_PREVIEW_ORIGIN'):
    from fastapi import WebSocket
    from starlette.concurrency import run_in_threadpool
    from starlette.datastructures import UploadFile as BufferedFile

    @app.websocket('/scan')
    async def scan_socket(ws: WebSocket):
        if ws.headers.get('origin') not in {os.environ['GUARD_PREVIEW_ORIGIN'], 'http://localhost:3000', 'http://127.0.0.1:3000'}:
            return await ws.close()
        await ws.accept()
        try:
            msg = await ws.receive()
            if msg.get('bytes'):
                data = msg['bytes']
                if len(data)>4000000:
                    raise HTTPException(413,'Try a smaller file.')
                result = await run_in_threadpool(predict, BufferedFile(io.BytesIO(data),size=len(data)),.5,False)
                await ws.send_json(result)
            elif msg.get('text'):
                link=PublicLink.model_validate_json(msg['text'])
                response=await run_in_threadpool(media,link)
                await ws.send_json(response)
        except HTTPException as exc:
            await ws.send_json({'error':exc.detail})
        except Exception:
            await ws.send_json({'error':'Could not process this file or link.'})
        finally:
            await ws.close()
