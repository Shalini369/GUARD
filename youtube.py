"""Bounded public YouTube extraction. No login credentials or browser cookies."""
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit


class VideoError(ValueError):
    pass


def canonical(url):
    u = urlsplit(url)
    path = u.path.strip('/').split('/')
    if path == ['watch']:
        key = parse_qs(u.query).get('v', [''])[0]
    elif u.hostname in ('youtu.be', 'www.youtu.be') and len(path) == 1:
        key = path[0]
    elif len(path) == 2 and path[0] in ('shorts', 'embed', 'live', 'v'):
        key = path[1]
    else:
        key = ''
    if not re.fullmatch(r'[a-zA-Z0-9_-]{11}', key):
        raise VideoError('Paste a single YouTube video link, not a channel or playlist.')
    return 'https://www.youtube.com/watch?v=' + key


def choose(info, cap):
    candidates = []
    for fmt in info.get('formats', []):
        stream = urlsplit(fmt.get('url') or '')
        if (stream.scheme != 'https' or not (stream.hostname or '').endswith('.googlevideo.com')
                or stream.username is not None or stream.port not in (443,None)
                or fmt.get('protocol') != 'https' or fmt.get('ext') not in ('webm','mp4')
                or fmt.get('has_drm') or fmt.get('vcodec') == 'none'):
            continue
        size = fmt.get('filesize') or fmt.get('filesize_approx') or 0
        if size > cap:
            continue
        height = fmt.get('height') or 480
        candidates.append(((abs(height-480), not size, size),fmt))
    return [fmt for _,fmt in sorted(candidates,key=lambda c:c[0])]


def youtube_video(url, opts, cap, deadline):
    import yt_dlp
    url = canonical(url)

    def limit(event):
        if event.get('downloaded_bytes',0) > cap:
            raise VideoError('This video exceeds 50 MB. Upload a shorter clip.')
        if time.monotonic() > deadline:
            raise VideoError('YouTube took too long. Upload a short clip or try again.')

    with TemporaryDirectory(prefix='guard-') as directory:
        path = Path(directory)/'clip'
        opts = dict(opts, outtmpl=str(path), max_filesize=cap, skip_download=False,
                    progress_hooks=[limit], nopart=True, fixup='never', continuedl=False,
                    ignore_no_formats_error=False, noprogress=True, http_chunk_size=5*1024**2)
        last = ''
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False, ie_key='Youtube', process=False)
                if not info or info.get('is_live'):
                    raise VideoError('Use a public recorded video, not a live broadcast.')
                formats = choose(info,cap)
                if not formats:
                    raise VideoError('No accessible MP4 or WebM under 50 MB. Upload a short clip instead.')
                for fmt in formats[:3]:
                    limit({})
                    path.unlink(missing_ok=True)
                    try:
                        # Use the extractor's own network stack and per-format headers.
                        item = {**info, **fmt}
                        item['http_headers'] = {**(info.get('http_headers') or {}), **(fmt.get('http_headers') or {})}
                        ok, _ = ydl.dl(str(path),item)
                        if ok and path.exists() and 0 < path.stat().st_size <= cap:
                            data = path.read_bytes()
                            if data[4:8] == b'ftyp':
                                return data,'video/mp4'
                            if data.startswith(bytes.fromhex('1a45dfa3')):
                                return data,'video/webm'
                    except VideoError:
                        raise
                    except Exception as exc:
                        last = str(exc).lower()
        except VideoError:
            raise
        except Exception as exc:
            last = str(exc).lower()
        if 'tunnel connection failed' in last or 'proxyerror' in last:
            raise VideoError('The server network blocked access to YouTube. Try a local run or upload a clip.')
        if any(s in last for s in ('sign in','private video','age-restricted','members-only')):
            raise VideoError('YouTube requires account access. Guard can only read public videos.')
        if '403' in last:
            raise VideoError('YouTube denied this server access. Try a different public clip or upload the file.')
        raise VideoError('YouTube did not provide a readable video. Upload a clip or try again later.')
