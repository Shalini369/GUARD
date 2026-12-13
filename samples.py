"""Reduce linked media to scored thumbnails before it crosses the response limit."""
import base64
import io
import math
import time

from PIL import Image, ImageOps


def score_sample(im, at, infer, edge):
    if min(im.size)<32 or im.width*im.height>20_000_000:
        raise ValueError("Unsupported dimensions")
    score = infer(im)[0]
    im.thumbnail((edge,edge))
    buf = io.BytesIO()
    im.save(buf,format="JPEG",quality=83)
    return dict(t=at,score=score,src="data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode("ascii"))


def analyze(data, kind, infer):
    if kind=="image":
        with Image.open(io.BytesIO(data),formats=["JPEG","PNG","WEBP","BMP"]) as source:
            if source.width*source.height>20_000_000:
                raise ValueError("Too large")
            return [score_sample(ImageOps.exif_transpose(source).convert("RGB"),0,infer,750)]

    import av
    if data[4:8]==b"ftyp":
        fmt="mov"
    elif data.startswith(bytes.fromhex("1a45dfa3")):
        fmt="matroska"
    elif data.startswith(b"OggS"):
        fmt="ogg"
    else:
        raise ValueError("Unknown container")
    start=time.monotonic()
    with av.open(io.BytesIO(data),format=fmt,options={"protocol_whitelist":"pipe","enable_drefs":"0"}) as clip:
        track=clip.streams.video[0]
        track.thread_count=2
        if track.width*track.height>9_000_000 or min(track.width,track.height)<32:
            raise ValueError("Unsupported frame dimensions")
        duration=float(track.duration*track.time_base) if track.duration else (clip.duration or 0)/av.time_base
        if not 0<duration<86400:
            raise ValueError("Missing duration")
        count=min(8, max(1,math.ceil(duration*2)))
        samples=[]
        origin=track.start_time or 0
        for i in range(count):
            t=duration*(i+.5)/count
            clip.seek(origin+int(t/track.time_base),stream=track,backward=True)
            chosen=None
            for frame in clip.decode(track):
                if time.monotonic()-start>16:
                    raise TimeoutError()
                if frame.pts is None:
                    continue
                chosen=frame
                if (frame.pts-origin)*track.time_base>=t:
                    break
            if chosen is not None:
                at=float((chosen.pts-origin)*track.time_base)
                if not samples or at>samples[-1]["t"]:
                    samples.append(score_sample(chosen.to_image(),at,infer,200))
        if not samples:
            raise ValueError("No video frames")
        return samples
