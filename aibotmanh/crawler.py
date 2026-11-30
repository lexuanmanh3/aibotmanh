"""Bounded public HTTPS reader with pinned DNS, robots and no ambient credentials."""

from dataclasses import dataclass
import hashlib
import fnmatch
from html.parser import HTMLParser
import http.client
import ipaddress
import queue
import re
import socket
import ssl
import threading
import time
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from aibotmanh.sensitive import reject_secrets

USER_AGENT='AIBotManhResearch/1.0'
MAX_BYTES=1_048_576
_dns_slots=threading.BoundedSemaphore(2)


class CrawlError(Exception):
    def __init__(self,code):
        self.code=code
        super().__init__(code)


def host_name(value):
    value=value.strip().lower()
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?',value) or '..' in value or '.' not in value:
        raise CrawlError('invalid_domain')
    if any(not label or len(label)>63 or label.startswith('-') or label.endswith('-') for label in value.split('.')):
        raise CrawlError('invalid_domain')
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if value.endswith(('.local','.localhost','.internal','.test','.invalid','.example')):
            raise CrawlError('invalid_domain')
        return value
    raise CrawlError('ip_literal_forbidden')


def normalize_url(value,hosts):
    try:
        reject_secrets(value)
        if any(ord(c)<33 or ord(c)>126 for c in value) or '\\' in value:
            raise ValueError()
        p=urlsplit(value)
        host=host_name(p.hostname or '')
        if p.scheme!='https' or p.username or p.password or p.port not in (None,443) or p.query or p.fragment or host not in hosts:
            raise ValueError()
        if re.search(r'%(?:0[0-9a-f]|1[0-9a-f]|7f)',p.path,re.I):
            raise ValueError()
        decoded=unquote(p.path)
        reject_secrets(decoded)
        if '\\' in decoded or '%' in decoded or any(part in ('.','..') for part in decoded.split('/')):
            raise ValueError()
        return urlunsplit(('https',host,p.path or '/', '', ''))
    except (ValueError,UnicodeError):
        raise CrawlError('url_not_allowed') from None


def public_address(value):
    ip=ipaddress.ip_address(value)
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and not getattr(ip,'is_site_local',False) and not (ip.version==6 and (
        ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in ipaddress.ip_network('64:ff9b::/96') or ip in ipaddress.ip_network('64:ff9b:1::/48')))


def resolve_public(host):
    if not _dns_slots.acquire(blocking=False):
        raise CrawlError('dns_busy')
    output=queue.Queue(maxsize=1)
    def work():
        try:
            output.put(socket.getaddrinfo(host,443,type=socket.SOCK_STREAM))
        except OSError:
            output.put(None)
        finally:
            _dns_slots.release()
    threading.Thread(target=work,daemon=True).start()
    try:
        addresses=output.get(timeout=5)
    except queue.Empty:
        raise CrawlError('dns_timeout') from None
    if not addresses:
        raise CrawlError('dns_failed')
    if not all(public_address(row[4][0]) for row in addresses):
        raise CrawlError('private_or_special_address_blocked')
    return addresses[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,address):
        super().__init__(host,443,timeout=5,context=ssl.create_default_context())
        self.address=address

    def connect(self):
        family,socktype,proto,_,target=self.address
        raw=socket.socket(family,socktype,proto)
        try:
            raw.settimeout(self.timeout)
            raw.connect(target)  # Numeric validated address; no second DNS resolution.
            if ipaddress.ip_address(raw.getpeername()[0])!=ipaddress.ip_address(target[0]):
                raise CrawlError('peer_address_mismatch')
            self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


@dataclass
class Response:
    status:int
    headers:dict
    body:bytes


def request_once(url):
    host=urlsplit(url).hostname
    connection=PinnedHTTPS(host,resolve_public(host))
    try:
        connection.request('GET',urlsplit(url).path or '/',headers={
            'User-Agent':USER_AGENT,'Accept':'text/html, text/plain;q=0.9',
            'Accept-Encoding':'identity','Connection':'close'})
        response=connection.getresponse()
        headers={key.lower():value for key,value in response.getheaders()}
        if headers.get('content-encoding','identity').lower()!='identity':
            raise CrawlError('encoded_response_unsupported')
        declared=int(headers['content-length']) if 'content-length' in headers else None
        if declared is not None and (declared<0 or declared>MAX_BYTES):
            raise CrawlError('response_too_large')
        body=bytearray()
        deadline=time.monotonic()+10
        while len(body)<=MAX_BYTES:
            if time.monotonic()>deadline:
                raise CrawlError('response_deadline_exceeded')
            chunk=response.read1(min(65536,MAX_BYTES+1-len(body)))
            if not chunk:
                break
            body.extend(chunk)
        if len(body)>MAX_BYTES:
            raise CrawlError('response_too_large')
        if declared is not None and len(body)!=declared:
            raise CrawlError('incomplete_response')
        return Response(response.status,headers,bytes(body))
    except (OSError,http.client.HTTPException,ValueError):
        raise CrawlError('network_or_protocol_error') from None
    finally:
        connection.close()


def decode(response):
    charset=re.search(r'charset=["\x27]?([\w-]+)',response.headers.get('content-type',''),re.I)
    encoding=charset.group(1) if charset else 'utf-8'
    if encoding.lower() not in ('utf-8','utf8','us-ascii','ascii','iso-8859-1','windows-1252'):
        raise CrawlError('charset_unsupported')
    return response.body.decode(encoding,errors='replace')


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored=0;self.in_title=False;self.in_h1=False
        self.title=[];self.h1=[];self.text=[];self.description=''

    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript','template'):
            self.ignored+=1
        if self.ignored:
            return
        if tag=='title':self.in_title=True
        if tag=='h1':self.in_h1=True
        attrs=dict(attrs)
        if tag=='meta' and (attrs.get('name') or '').lower()=='description':
            self.description=(attrs.get('content') or '')[:1000]

    def handle_endtag(self,tag):
        if tag in ('script','style','noscript','template') and self.ignored:
            self.ignored-=1
        if tag=='title':self.in_title=False
        if tag=='h1':self.in_h1=False

    def handle_data(self,data):
        if self.ignored:return
        self.text.append(data)
        if self.in_title:self.title.append(data)
        if self.in_h1:self.h1.append(data)


class PublicCrawler:
    def __init__(self,hosts,before_request):
        self.hosts=hosts;self.before_request=before_request
        self.robots={};self.last_request=0;self.deadline=time.monotonic()+60

    def fetch(self,url,delay=1,allowed=None):
        for hop in range(4):
            url=normalize_url(url,self.hosts)
            if allowed:
                required_delay=allowed(url)
                if not required_delay:raise CrawlError('robots_disallowed')
                delay=max(delay,required_delay)
            wait=max(0,delay-(time.monotonic()-self.last_request))
            if time.monotonic()+wait>self.deadline:
                raise CrawlError('crawl_deadline_exceeded')
            if wait:time.sleep(wait)
            self.before_request()  # Atomic persisted policy/run/quota gate, no network under DB transaction.
            try:
                response=request_once(url)
            finally:
                self.last_request=time.monotonic()
            if response.status in (301,302,303,307,308):
                target=response.headers.get('location','')
                if not target or hop==3:raise CrawlError('redirect_limit_or_missing_location')
                url=normalize_url(urljoin(url,target),self.hosts)
                continue
            return url,response
        raise CrawlError('redirect_limit_or_missing_location')

    def robots_for(self,url):
        host=urlsplit(url).hostname
        if host not in self.robots:
            final,response=self.fetch('https://'+host+'/robots.txt')
            if urlsplit(final).hostname!=host:
                raise CrawlError('robots_cross_host_redirect_unsupported')
            parser=RobotFileParser()
            if response.status in (404,410):
                parser.parse([])
                status='missing_'+str(response.status)
                denied=[]
            elif response.status==200:
                if response.headers.get('content-type','').split(';')[0].lower().strip()!='text/plain':
                    raise CrawlError('robots_content_type_unsupported')
                text=decode(response)
                parser.parse(text.splitlines());status='fetched'
                # Conservative subset: honor every Disallow, including other UA
                # groups; Allow cannot weaken one. Full RFC9309 parser deferred.
                denied=[line.split(':',1)[1].split('#',1)[0].strip() for line in text.splitlines()
                        if re.match(r'^\s*disallow\s*:',line,re.I)]
                denied=[value for value in denied if value]
                if len(denied)>200 or any(len(value)>2000 or not value.startswith('/') for value in denied):
                    raise CrawlError('robots_rule_limit_or_invalid_path')
                patterns=[]
                for value in denied:
                    anchored=value.endswith('$')
                    value=value[:-1] if anchored else value
                    value=unquote(value)
                    # Only * is a robots wildcard; ? and [ remain literal.
                    glob=''.join('[?]' if c=='?' else '[[]' if c=='[' else c for c in value)
                    patterns.append(re.compile(fnmatch.translate(glob+('' if anchored else '*'))))
                denied=patterns
            else:
                raise CrawlError('robots_unavailable')
            delay=parser.crawl_delay(USER_AGENT) or 1
            rate=parser.request_rate(USER_AGENT)
            if rate:delay=max(delay,rate.seconds/max(1,rate.requests))
            if delay>5:raise CrawlError('robots_delay_exceeds_run_limit')
            self.robots[host]=(parser,max(1,delay),status,hashlib.sha256(response.body).hexdigest(),denied)
        return self.robots[host]

    def page(self,url):
        url=normalize_url(url,self.hosts)
        parser,delay,robots_status,robots_hash,_=self.robots_for(url)
        def allowed(target):
            target_parser,target_delay,_,_,denied=self.robots_for(target)
            path=unquote(urlsplit(target).path)
            return target_delay if target_parser.can_fetch(USER_AGENT,target) and not any(pattern.match(path) for pattern in denied) else False
        final,response=self.fetch(url,delay,allowed)
        if response.status!=200:
            raise CrawlError('http_status_'+str(response.status))
        content_type=response.headers.get('content-type','').split(';')[0].lower().strip()
        if content_type not in ('text/html','application/xhtml+xml','text/plain'):
            raise CrawlError('content_type_unsupported')
        text=decode(response)
        reject_secrets(text)
        parser=PageParser()
        if content_type=='text/plain':parser.text=[text]
        else:parser.feed(text)
        result={'requested_url':url,'url':final,'source_status':'fetched_public_https',
            'fetched_at':time.time(),'http_status':response.status,'bytes':len(response.body),
            'body_sha256':hashlib.sha256(response.body).hexdigest(),'content_type':content_type,
            'title':' '.join(' '.join(parser.title).split())[:300],
            'description':parser.description,'h1_text':' '.join(' '.join(parser.h1).split())[:1000],
            'excerpt':' '.join(' '.join(parser.text).split())[:12000],
            'robots_status':robots_status,'robots_sha256':robots_hash,
            'robots_checks':[{'host':host,'status':rules[2],'body_sha256':rules[3]} for host,rules in self.robots.items()],
            'verification':'untrusted_fetched_not_owner_confirmed'}
        reject_secrets(str(result))
        return result
