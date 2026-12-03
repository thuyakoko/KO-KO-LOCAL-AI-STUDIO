"""Short-lived, opaque-origin previews of static project snapshots."""
import mimetypes
import posixpath
import re
import secrets
import time
from urllib.parse import quote, unquote, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import Response
from lxml import html, etree
from pydantic import BaseModel

router = APIRouter()
sessions = {}

class Preview(BaseModel):
    entry: str = 'index.html'


def rewrite_roots(text, prefix, css=False):
    # Only complete quoted asset paths, never JS regex literals or a bare "/".
    pattern=r"([\"'`])(/(?!/)[A-Za-z0-9_./%+@-]+\.[A-Za-z0-9]+(?:[?#][^\"'`\s]*)?)\1"
    text=re.sub(pattern,lambda m:m[1]+prefix+m[2][1:]+m[1],text)
    if css:
        text=re.sub(r'url\(\s*/(?!/)([^)\s]+)\s*\)',lambda m:'url('+prefix+m[1]+')',text)
    return text


@router.post('/api/projects/{pid}/preview-site')
async def start_preview(pid:str,body:Preview,request:Request):
    import project_workspace as work
    await work.guard(request)
    files=work.read_files(pid)
    entry=work.checked_path(body.entry)
    if not entry.endswith('.html') or entry not in files:
        work.fail('Select an HTML entry file. For React/Vite source projects, import the built website output first.')
    try:
        document=html.document_fromstring(files[entry])
    except (etree.ParserError,ValueError):
        work.fail('This HTML entry is empty or invalid.')
    for script in document.xpath('//script[@src]'):
        src=urlsplit(script.get('src')).path
        if src.endswith(('.tsx','.jsx','.ts')):
            work.fail('This project needs a build step. Import its built dist folder to preview React/Vite here. No package scripts were executed.')
    now=time.monotonic()
    for token in list(sessions):
        if sessions[token]['expires']<now:
            del sessions[token]
    if len(sessions)>=16:
        del sessions[next(iter(sessions))]
    token=secrets.token_urlsafe(32)
    assets=work.read_assets(pid)
    sessions[token]={'files':{**{n:t.encode() for n,t in files.items()},**assets},'expires':now+1800,'origin':str(request.base_url).rstrip('/'),'root':posixpath.dirname(entry)}
    prefix='/api/project-preview/'+token+'/'
    missing=[]
    for element in document.xpath('//*[@src or @href]'):
        url=element.get('src') or element.get('href')
        parsed=urlsplit(url)
        if not parsed.scheme and not parsed.netloc and parsed.path:
            path=posixpath.normpath(posixpath.join(posixpath.dirname(entry),parsed.path.lstrip('/')) if parsed.path.startswith('/') else posixpath.join(posixpath.dirname(entry),parsed.path))
            if path not in sessions[token]['files']:
                missing.append(path)
    return {'url':prefix+quote(entry,safe='/'),'missing_assets':sorted(set(missing)),
            'message':'Website preview ready. Local assets are supported; external resources and network requests are blocked.'}


@router.get('/api/project-preview/{token}/{path:path}')
async def preview_asset(token:str,path:str):
    import project_workspace as work
    session=sessions.get(token)
    if not session or session['expires']<time.monotonic():
        work.fail('Preview expired. Click Run website to refresh.',404)
    # Resolve only exact snapshot keys; never map URLs to filesystem paths.
    if any(p in ('.','..') for p in path.split('/')) or path not in session['files']:
        work.fail('This asset was not imported.',404)
    prefix='/api/project-preview/'+token+'/'
    asset_prefix=prefix+(session['root']+'/' if session['root'] else '')
    content=session['files'][path]
    suffix=posixpath.splitext(path)[1].lower()
    media={'.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.html':'text/html','.svg':'image/svg+xml'}.get(suffix,mimetypes.guess_type(path)[0] or 'application/octet-stream')
    if suffix in ('.js','.mjs','.css'):
        content=rewrite_roots(content.decode(),asset_prefix,css=suffix=='.css').encode()
    elif suffix=='.html':
        document=html.document_fromstring(content)
        for node in document.xpath('//base | //meta[translate(@http-equiv,"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz")="refresh"]'):
            node.getparent().remove(node)
        for element in document.iter():
            for attr in ('src','href','poster','action'):
                value=element.get(attr)
                if value and value.startswith('/') and not value.startswith('//'):
                    element.set(attr,asset_prefix+value[1:])
            if element.get('srcset'):
                element.set('srcset',re.sub(r'(^|,|\s)/(?!/)',lambda m:m[1]+asset_prefix,element.get('srcset')))
            if element.tag in ('script','style') and element.text:
                element.text=rewrite_roots(element.text,asset_prefix,css=element.tag=='style')
        content=html.tostring(document,encoding='utf-8',doctype='<!doctype html>')
    # No same-origin permission: project scripts cannot read the app's DOM,
    # cookies or storage. The token exposes only this immutable project snapshot.
    asset_source=session['origin']+prefix
    policy=f"sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' {asset_source}; style-src 'unsafe-inline' {asset_source}; img-src data: {asset_source}; font-src data: {asset_source}; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; worker-src 'none'; frame-ancestors 'self'"
    return Response(content,media_type=media,headers={'Content-Security-Policy':policy,'Access-Control-Allow-Origin':'*','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'})
