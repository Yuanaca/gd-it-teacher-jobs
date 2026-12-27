"""访问政府栏目和已核实的学校官网。在内存中读取表格，绝不执行附件。"""
import ssl, subprocess, os, shutil, gzip, hashlib, io, json, re, sys, time, unicodedata, warnings, zipfile
from pathlib import Path
from datetime import date
from urllib.parse import urljoin, urlsplit, urlunsplit, quote, urldefrag,unquote
from urllib.request import Request, build_opener, HTTPRedirectHandler, HTTPSHandler
from concurrent.futures import ThreadPoolExecutor
from lxml import html
sys.path.insert(0,str(Path(__file__).resolve().parent/'vendor'))
BASE=Path(__file__).resolve().parent
OUT=BASE.parent
DATA=BASE/'数据'
CACHE=DATA/'缓存'
SOURCES=json.loads((BASE/'来源.json').read_text('utf-8-sig'))
MAX=20*1024*1024
def clean(s):
    return re.sub(r'\s+', '',unicodedata.normalize('NFKC',str(s or '')).replace('\u200b',''))
def safe(u):
    try:
        p=urlsplit(u)
        return bool(p.scheme in ('http','https') and p.hostname and (p.hostname.endswith('.gov.cn') or p.hostname in ('www.egsssy.cn','egsssy.cn','www.shenzhong.net','www.sfls.net.cn')) and p.username is None and p.password is None and p.port in (None,80,443))
    except ValueError:return False
def normalize(u):
    p=urlsplit(urldefrag(u.strip())[0])
    if not safe(u): raise ValueError('仅抓取政府官网和名单内学校官网')
    return urlunsplit(('https',p.netloc,quote(p.path,safe="/%:@~_-.,+()"),quote(p.query,safe="=&%:,@/+-_."),''))
class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,normalize(newurl))
def cachefile(u):return CACHE/hashlib.sha256(normalize(u).encode()).hexdigest()
def _https(req,timeout,legacy=False):
    ctx=ssl.create_default_context()
    if legacy:ctx.maximum_version=ssl.TLSVersion.TLSv1_2
    with build_opener(Redirect(),HTTPSHandler(context=ctx)).open(req,timeout=timeout) as r:
        raw=r.read(MAX+1)
        if r.headers.get('Content-Encoding')=='gzip':
            raw=gzip.GzipFile(fileobj=io.BytesIO(raw)).read(MAX+1)
        return raw
def _retry(req,timeout,err):
    """对握手兼容性和短暂连接错误最多重试一次，不放宽证书校验。"""
    reason=getattr(err,'reason',err)
    code=getattr(err,'code',None)
    if isinstance(reason,ssl.SSLCertVerificationError) or (code and code not in (408,500,502,503,504)):
        raise err
    handshake=isinstance(reason,ssl.SSLError)
    if not handshake and not code and not isinstance(reason,(TimeoutError,ConnectionError)):
        raise err
    if sys.platform=='win32' and handshake:
        exe=Path(os.environ['SystemRoot'])/'System32'/'curl.exe'
        if exe.is_file():
            p=subprocess.run([str(exe),'-q','--tlsv1.2','--tls-max','1.2','-sSf','--max-time',str(timeout),'--max-filesize',str(MAX),req.full_url],capture_output=True,timeout=timeout+3)
            if p.returncode or not p.stdout:raise OSError(str(err)[:80]+' / '+p.stderr.decode(errors='ignore')[:60]) from err
            return p.stdout
    if not handshake:time.sleep(0.7)
    return _https(req,timeout,legacy=handshake)
def fetch(u,ttl=24*3600,timeout=10):
    u=normalize(u)
    key=cachefile(u)
    if key.exists() and time.time()-key.stat().st_mtime < ttl:return key.read_bytes()
    req=Request(u,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36','Accept':'*/*','Accept-Encoding':'identity'})
    try:
        raw=_https(req,timeout)
    except OSError as err:
        raw=_retry(req,timeout,err)
    if not raw or len(raw)>MAX: raise ValueError('空响应或附件大于20MB')
    if ttl:
        CACHE.mkdir(exist_ok=True,parents=True)
        key.write_bytes(raw)
    return raw
def page(u,**kw):
    raw=fetch(u,**kw)
    try:s=raw.decode('utf-8-sig')
    except UnicodeDecodeError:s=raw.decode('gb18030',errors='replace')
    return html.fromstring(s)
def links(d,u):
    seen=set()
    for a in d.xpath('//a[@href]'):
        try:addr=urljoin(u,a.get('href').strip())
        except ValueError:continue
        if not safe(addr):continue
        addr=normalize(addr)
        t=max((clean(a.get('title')),clean(a.text_content())),key=len)
        if not t and re.search(r'\.(xlsx?|zip|pdf|docx?|rar|7z)(?:$|\?)',addr,re.I):
            t=clean(unquote(urlsplit(addr).path.rsplit('/',1)[-1]))
        if not t or (addr,t) in seen:continue
        seen.add((addr,t))
        yield addr,t,a
def dt(s):
    for m in re.finditer(r'(20\d\d)[年/.\-](\d{1,2})[月/.\-](\d{1,2})',s):
        try:return date(*map(int,m.groups())).isoformat()
        except ValueError:pass
    return ''
def _post_date(a):
    # 仅在当前公告条目内取日期，不能把整列首行的日期套给其他公告。
    for node in (a,a.getparent(),a.getparent().getparent() if a.getparent() is not None else None):
        if node is None:break
        if node is not a:
            peers=node.xpath('.//a[@href]')
            if any(peer.get('href')!=a.get('href') and len(clean(peer.text_content()))>5 for peer in peers):
                break
        for value in node.xpath('.//time/@datetime | @datetime | @data-date'):
            day=dt(value)
            if day:return day
        if node is not a:
            day=dt(clean(' '.join(node.xpath('.//text()[not(ancestor::a)]')))[:350])
            if day:return day
    return dt(clean(a.text_content())[:350])
def targets(u,ttl=3600):
    d=page(u,ttl=ttl)
    result={}
    for addr,t,a in links(d,u):
        if 'post_' not in addr and '/textnewslist_25/' not in addr and '/sys-nd/' not in addr and 'nd.jsp?id=' not in addr and not re.search(r'/(?:t?\d{6,}|\d{4}-\d{2})',addr):continue
        if len(t)<6:continue
        day=_post_date(a)
        old,prev=result.get(addr,('',''))
        result[addr]=(max(old,t,key=len),prev or day)
    return [(a,t,d) for a,(t,d) in result.items()]
def files(d,u):
    return [(addr,t) for addr,t,a in links(d,u) if re.search(r'\.(xlsx?|zip|pdf|docx?|rar|7z)(?:$|\?)',addr,re.I)]
def many(func,seq,workers=4):
    def one(arg):
        try:return func(arg)
        except Exception as e:return ('ERROR',str(arg),str(e)[:145])
    with ThreadPoolExecutor(workers) as pool:return list(pool.map(one,seq))
