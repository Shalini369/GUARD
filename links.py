"""Fetch public HTTPS media only. Never forward user cookies or credentials."""
import ipaddress
import json
import os
import re
import socket
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, quote
import urllib3

class Metadata(HTMLParser):
    def __init__(self, kind):
        super().__init__()
        self.urls = []
        self.kind = kind
        self.structured = False

    def handle_endtag(self, tag):
        if tag == 'script':
            self.structured = False

    def handle_data(self, data):
        if not self.structured:
            return
        try:
            obj = json.loads(data)
        except ValueError:
            return
        for entry in obj if isinstance(obj,list) else [obj]:
            if not isinstance(entry,dict):
                continue
            if entry.get('@type') == self.kind.title()+'Object':
                link = entry.get('contentUrl')
                if isinstance(link,str):
                    self.urls.insert(0,link)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'script':
            self.structured = a.get('type') == 'application/ld+json'
        key = a.get('property') or a.get('name')
        if tag == 'meta' and key in {f'og:{self.kind}',f'og:{self.kind}:url',
                f'og:{self.kind}:secure_url',f'twitter:{self.kind}',f'twitter:{self.kind}:src'}:
            self.urls.append(a.get('content'))
        if self.kind == 'video' and tag in ('video','source'):
            self.urls.append(a.get('src'))


def fetch(url, cap, deadline):
    for _ in range(5):
        if len(url)>4096 or '\\' in url or any(ord(c)<32 for c in url):
            raise ValueError('Invalid link.')
        u = urlsplit(url)
        host = u.hostname
        if u.scheme!='https' or not host or u.username is not None or u.port not in (None,443) or '%' in host:
            raise ValueError('Use a public HTTPS link.')
        host = host.encode('idna').decode('ascii')
        if not re.fullmatch(r'[a-z0-9.-]+',host) or '.' not in host:
            raise ValueError('Use a public website.')
        addresses = [ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)]
        if not addresses or any(not a.is_global or a.is_multicast or a.version==6 and
                (a.ipv4_mapped or a.sixtofour or a.teredo or a in ipaddress.ip_network('64:ff9b::/96')) for a in addresses):
            raise ValueError('Private network links are unavailable.')
        target = quote((u.path or '/')+('?' + u.query if u.query else ''),safe="/?=&%;:+@!$,~()*'-")
        if os.getenv('CODEX_PROXY_CERT') and os.getenv('HTTPS_PROXY'):
            pool = urllib3.ProxyManager(os.environ['HTTPS_PROXY'])
            target = 'https://'+host+target
        else:
            pool = urllib3.HTTPSConnectionPool(str(addresses[0]),server_hostname=host,assert_hostname=host)
        if time.monotonic() >= deadline:
            raise TimeoutError()
        try:
            r = pool.request('GET',target,redirect=False,retries=False,preload_content=False,
                timeout=urllib3.Timeout(connect=5,read=9),headers={'Host':host,'User-Agent':'GUARD/1.0','Accept-Encoding':'identity'})
            try:
                if r.status in (301,302,303,307,308):
                    url = urljoin(url,r.headers['Location'])
                    continue
                if r.status!=200 or r.headers.get('Content-Encoding','identity')!='identity':
                    raise ValueError('This site blocked access. Try a direct media link or upload the file.')
                mime = r.headers.get('Content-Type','').split(';')[0].lower()
                limit = min(cap,2_000_000) if mime.startswith(('text/','application/json')) else cap
                data = bytearray()
                for chunk in r.stream(65536,decode_content=False):
                    if time.monotonic()>deadline:
                        raise TimeoutError()
                    if len(data)+len(chunk)>limit:
                        raise ValueError('This link is too large. Try a smaller file or upload from your device.')
                    data.extend(chunk)
                return bytes(data),mime,url
            finally:
                r.close()
        finally:
            if isinstance(pool,urllib3.ProxyManager):
                pool.clear()
            else:
                pool.close()
    raise ValueError('Too many redirects. Try a direct media link.')


def resolve(url, kind):
    deadline = time.monotonic()+24
    cap = (25 if kind=='image' else 50)*1024**2
    if kind == 'video':
        if __package__:
            from .extract import identify, extract
        else:
            from extract import identify, extract
        site = identify(url)
        if site == 'Youtube':
            try:
                return extract(url, site, cap, deadline, fetch)
            except ValueError as exc:
                raise ValueError(str(exc)) from exc
        if site:
            try:
                video = extract(url, site, cap, deadline, fetch)
                if video:
                    return video
            except Exception:
                pass  # Some public posts only provide a structured media URL.
    tweet = re.fullmatch(r'https://(?:www\.|mobile\.)?(?:x|twitter)\.com/[^/]+/status/(\d+).*',url)
    if tweet:
        try:
            raw,_,_ = fetch('https://cdn.syndication.twimg.com/tweet-result?id='+tweet[1]+'&lang=en&token=a',2000000,deadline)
            for item in json.loads(raw).get('mediaDetails',[]):
                if kind=='image' and item.get('type')=='photo':
                    url=item['media_url_https']
                    break
                if kind=='video' and item.get('video_info'):
                    options=[v for v in item['video_info']['variants'] if v['content_type']=='video/mp4']
                    url=min(options,key=lambda v:abs(v.get('bitrate',0)-800000))['url']
                    break
        except Exception:
            pass
    data,mime,final = fetch(url,cap,deadline)
    if mime=='text/html':
        parser=Metadata(kind)
        parser.feed(data.decode('utf8','replace'))
        for link in dict.fromkeys(filter(None,parser.urls[:4])):
            try:
                body,typ,_=fetch(urljoin(final,link),cap,deadline)
                if typ.startswith(kind+'/'):
                    return body,typ
            except Exception:
                continue
        raise ValueError('No public media found. Private posts and login pages need a file upload.')
    if not mime.startswith(kind+'/'):
        raise ValueError('Check the media type or paste a direct '+kind+' link.')
    return data,mime
