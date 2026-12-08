"""Package prebuilt repository assets without executing repository code."""
import base64
import html
import posixpath
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

MAX_BUNDLE = 8 * 1024 * 1024
MIMES = {'.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.gif':'image/gif',
         '.webp':'image/webp', '.svg':'image/svg+xml', '.ico':'image/x-icon',
         '.woff':'font/woff', '.woff2':'font/woff2', '.ttf':'font/ttf'}


class Bundle(HTMLParser):
    def __init__(self, entry, root, read):
        super().__init__(convert_charrefs=False)
        self.entry, self.root, self.read = entry, root, read
        self.output, self.files, self.deferred = [], {}, []
        self.skip, self.style, self.in_script = False, False, False

    def path(self, value, source):
        u = urlsplit(value)
        if u.scheme or u.netloc or '\\' in value:
            raise ValueError('External dependency: '+value[:100]+'. Bundle dependencies locally before importing.')
        path = unquote(u.path)
        path = posixpath.normpath(posixpath.join(self.root if path.startswith('/') else posixpath.dirname(source), path.lstrip('/')))
        if path.startswith('../') or path == '..' or path.startswith('/') or not re.fullmatch(r'[\w./@+-]+', path):
            raise ValueError('Invalid asset path.')
        return path

    def asset(self, path):
        if path not in self.files:
            if len(self.files) >= 80: raise ValueError('Use at most 80 frontend assets.')
            self.files[path] = self.read(path)
            if sum(map(len,self.files.values())) > MAX_BUNDLE: raise ValueError('Frontend assets exceed 8 MB.')
        return self.files[path]

    def data_url(self, value, source):
        if value.startswith(('data:', '#')): return value
        path = self.path(value, source)
        mime = MIMES.get(posixpath.splitext(path)[1].lower())
        if not mime: raise ValueError('Unsupported media asset: '+path)
        return 'data:'+mime+';base64,'+base64.b64encode(self.asset(path)).decode()

    def css(self, value, source):
        if re.search(r'@import\b',value,re.I): raise ValueError('Bundle CSS @import rules before importing.')
        value = re.sub(r'url\(\s*([\'"]?)(.*?)\1\s*\)',lambda m:'url("'+self.data_url(m[2].strip(),source)+'")',value,flags=re.I)
        return value.replace('</style', '<\\/style')

    def script(self, value):
        if re.search(r'\bimport\b\s*(?:\(|[\w*{\'"])|\bexport\s+[^;]*\bfrom\s*[\'"]|\bimport\.meta|\bnew\s+(?:Worker|SharedWorker)\b', value):
            raise ValueError('JavaScript needs a single bundle: disable code splitting, workers and import.meta references in the build.')
        return re.sub(r'</script',r'<\\/script',value,flags=re.I)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('iframe','object','embed','base') or tag=='meta' and a.get('http-equiv','').lower()=='refresh':
            raise ValueError('Embedded sites and redirects are unsupported.')
        if tag=='link':
            rel = a.get('rel','').lower()
            if rel in ('modulepreload','preload','preconnect','dns-prefetch'): return
            if rel=='stylesheet':
                path=self.path(a.get('href',''),self.entry)
                self.output.append('<style>'+self.css(self.asset(path).decode('utf-8'),path)+'</style>');return
        if tag=='script' and a.get('src'):
            path=self.path(a['src'],self.entry)
            if path.endswith(('.jsx','.tsx','.ts')): raise ValueError('Source code detected. Commit the built dist folder first.')
            code=self.script(self.asset(path).decode('utf-8'))
            # Module scripts retain deferred execution; classic scripts retain source order.
            target=self.deferred if 'defer' in a and a.get('type')!='module' else self.output
            target.append('<script'+(' type="module"' if a.get('type')=='module' else '')+'>'+code+'</script>')
            self.skip=True;return
        for key,value in list(a.items()):
            if value is None: continue
            if key=='style': a[key]=self.css(value,self.entry)
            if key=='srcset': raise ValueError('Use a single image src instead of srcset for portable imports.')
            if key in ('src','poster') or tag=='link' and key=='href': a[key]=self.data_url(value,self.entry)
            if key in ('action','formaction') and value: raise ValueError('Use the hub SDK for data instead of form endpoints.')
            if tag=='a' and key=='href' and not value.startswith('#'): raise ValueError('Use in-page anchors; external navigation is not supported inside imported apps.')
        self.output.append('<'+tag+''.join(' '+k+('="'+html.escape(v,quote=True)+'"' if v is not None else '') for k,v in a.items())+'>')
        self.style=tag=='style'
        self.in_script=tag=='script' and a.get('type','') not in ('application/json','application/ld+json')

    def handle_startendtag(self,tag,attrs): self.handle_starttag(tag,attrs)
    def handle_endtag(self,tag):
        if tag=='script' and self.skip: self.skip=False;return
        if tag=='body': self.output.extend(self.deferred);self.deferred=[]
        self.output.append('</'+tag+'>')
        if tag=='style': self.style=False
        if tag=='script': self.in_script=False
    def handle_data(self,value):
        if not self.skip: self.output.append(self.css(value,self.entry) if self.style else self.script(value) if self.in_script else value)
    def handle_entityref(self,name): self.output.append('&'+name+';')
    def handle_charref(self,name): self.output.append('&#'+name+';')
    def handle_decl(self,decl): self.output.append('<!'+decl+'>')
    def handle_comment(self,data): self.output.append('<!--'+data+'-->')


def bundle_frontend(entry, read):
    parser=Bundle(entry,posixpath.dirname(entry),read)
    raw=parser.asset(entry).decode('utf-8')
    if '<html' not in raw.lower() or '<body' not in raw.lower(): raise ValueError('Provide a complete HTML document with a body.')
    parser.feed(raw);parser.close()
    result=''.join(parser.output)
    if len(result.encode())>MAX_BUNDLE: raise ValueError('Packaged frontend exceeds 8 MB.')
    return result, sorted(parser.files)
