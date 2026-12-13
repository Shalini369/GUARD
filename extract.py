"""Resolve individual public posts with site-specific yt-dlp extractors."""
import re
import shutil
import time
from urllib.parse import urlsplit

SITES = {
    'youtube.com':'Youtube', 'youtube-nocookie.com':'Youtube', 'youtu.be':'Youtube',
    'instagram.com':'Instagram', 'twitter.com':'Twitter', 'x.com':'Twitter',
    'snapchat.com':'SnapchatSpotlight', 'vimeo.com':'Vimeo',
    'tiktok.com':'TikTok',
}


def identify(url):
    u = urlsplit(url)
    if u.scheme != 'https' or u.username is not None or u.port not in (443,None):
        return None
    host = re.sub(r'^(www|m|mobile|music)\.', '', u.hostname or '')
    return SITES.get(host)


class Quiet:
    def debug(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def extract(url, site, cap, deadline, fetch):
    import yt_dlp
    opts = dict(compat_opts={'no-certifi'}, noplaylist=True, playlistend=1, cachedir=False, quiet=True,
                logger=Quiet(), socket_timeout=5, retries=0, extractor_retries=0,
                skip_download=True, ignore_no_formats_error=True,
                js_runtimes={'node':{'path':shutil.which('node')}} if shutil.which('node') else {})
    if site == "SnapchatSpotlight":
        url = re.sub(r"/@[^/]+/spotlight/", "/spotlight/", url)
    if site=='Youtube':
        if __package__:
            from .youtube import youtube_video
        else:
            from youtube import youtube_video
        return youtube_video(url, opts, cap, deadline)
    with yt_dlp.YoutubeDL(opts) as ydl:
        ie = ydl.get_info_extractor(site)
        if not ie.suitable(url):
            return None
        info=ydl.extract_info(url,download=False,ie_key=site,process=False)
        if not info or info.get('is_live'):
            return None
        if info.get('entries') is not None:
            info=next((i for i in info['entries'] if i and i.get('formats')), {})
        formats=info.get('formats') or [info]
        choices=[]
        for f in formats:
            stream=f.get('url','')
            if not stream.startswith('https://') or f.get('has_drm') or f.get('vcodec')=='none':
                continue
            if f.get('protocol','https') != 'https' or f.get('ext','mp4') not in ('mp4','webm','mov'):
                continue
            size=f.get('filesize') or f.get('filesize_approx') or 0
            if size and size>cap:
                continue
            choices.append((abs((f.get('height') or 480)-480),stream))
        for _, stream in sorted(choices)[:2]:
            if time.monotonic()>deadline:
                break
            try:
                data,mime,_=fetch(stream,cap,deadline)
                if data[4:8]==b'ftyp':
                    return data,'video/mp4'
                if data.startswith(bytes.fromhex('1a45dfa3')):
                    return data,'video/webm'
            except (ValueError,OSError):
                continue
    return None
