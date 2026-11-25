#!/usr/bin/env python3
"""Backfill embedded resources from Wayback into HOST/CAPTURE/ in this dump.

The downloader reads saved HTML and CSS without running them. It writes to
a sibling DUMP-external directory unless --external-dump overrides it.
meta.json indexes the responses. A local SQLite database keeps the queue.
"""
import argparse
from collections import defaultdict, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from email.parser import BytesHeaderParser
from email.utils import parsedate_to_datetime
import fcntl
import hashlib
from heapq import heappop, heappush
from html import escape, unescape
from html.parser import HTMLParser
from http.client import HTTPException
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

WAYBACK = 'https://web.archive.org'
STAMP = re.compile(r'\d{14}')
REPLAY = re.compile(r'/web/(\d{14})[a-z_]*/(https?://.*)', re.I)
ATTR = re.compile(r'''([^\s=<>/]+)(\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s>]+))''')
BASE = re.compile(r'''<base\b[^>]*\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))''', re.I)
CSS_URL = re.compile(r'''url\(\s*(?:"([^"]*)"|'([^']*)'|([^)]*?))\s*\)|@import\s+["']([^"']+)["']''', re.I)
CSS_TOKEN = re.compile(r'/\*.*?\*/|' + CSS_URL.pattern, re.I | re.S)
SCRIPT_URL = re.compile(r'''["']((?:https?:)?//[^"'\s<>]+?\.(?:css|m?js|png|gif|jpe?g|svg|webp|ico|swf|jar)(?:\?[^"'\s<>]*)?)["']''', re.I)
DOCUMENT_WRITE = re.compile(
    r"""\bdocument\s*\.\s*write(?:ln)?\s*\(\s*(?P<literal>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")\s*\)""",
    re.S,
)
JS_ESCAPE = re.compile(r"\\(u\{[0-9A-Fa-f]{1,6}\}|u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2}|\r\n|.)", re.S)
HTML_START = re.compile(rb'^\s*(?:<\?xml[^>]*>\s*)?(?:<!doctype\s+html|<html|<head|<body|<frameset)\b', re.I)
WAYBACK_ERROR = re.compile(rb'<title>[^<]*(?:Internet Archive: Temporarily Offline|Wayback Machine|Service Unavailable)|Welcome to the US Petabox|This URL has been excluded from the Wayback Machine', re.I)
SIDECAR = '.external.json'
MANIFEST = 'meta.json'
LEGACY_INDEXES = ('external-captures.json', 'map.json')
NAME_LIMIT = 255
QUERY_SEPARATOR = '%3F'
WINDOWS_DEVICE = re.compile(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9]|LPT[1-9])(?:\.|$)', re.I)
HTML_SUFFIXES = {'.html', '.htm', '.xhtml', '.shtml', '.php', '.asp', '.aspx', '.jsp', '.svg'}
CAPTURE_TYPES = {
    '.css': 'text/css', '.gif': 'image/gif', '.htm': 'text/html', '.html': 'text/html',
    '.jpeg': 'image/jpeg', '.jpg': 'image/jpeg', '.js': 'application/javascript',
    '.mjs': 'application/javascript', '.png': 'image/png', '.svg': 'image/svg+xml',
    '.webp': 'image/webp',
}
QUEUE_STATE = 'tmp.external-resources.sqlite3'


def default_external_root(root):
    return root.with_name(root.name + '-external')


def instant(stamp):
    return datetime.strptime(stamp, '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc)


def replay_parts(url):
    parsed = urlsplit(url)
    if parsed.hostname != 'web.archive.org':
        return None
    path = parsed.path + ('?' + parsed.query if parsed.query else '')
    match = REPLAY.fullmatch(path)
    return match.groups() if match else None


def normalize(value, base=''):
    value = value.strip()
    if not value or value.startswith('#'):
        return None
    try:
        joined = urljoin(base, value)
        archived = replay_parts(joined)
        parsed = urlsplit(archived[1] if archived else joined)
        host = parsed.hostname
        if parsed.scheme not in ('http', 'https') or not host or parsed.username or parsed.password:
            return None
        host = host.rstrip('.').encode('idna').decode().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9.-]*', host) or host == 'web.archive.org':
            return None
        port = parsed.port
    except (ValueError, UnicodeError):
        return None
    netloc = host + (f':{port}' if port and port != {'http': 80, 'https': 443}[parsed.scheme] else '')
    path = quote(parsed.path or '/', safe="/%:@!$&'()*+,;=-._~")
    query = quote(parsed.query, safe="/%?:@!$&'()*+,;=-._~[]")
    return urlunsplit((parsed.scheme, netloc, path, query, ''))


def same_host(a, b):
    return a.removeprefix('www.') == b.removeprefix('www.')


def same_resource(a, b):
    a, b = urlsplit(a), urlsplit(b)
    return (same_host(a.netloc, b.netloc) and a.path == b.path and a.query == b.query)


def capture_url(stamp, url):
    return f'{WAYBACK}/web/{stamp}id_/{url}'


def css_urls(text, base, change):
    # Leave comments alone and retain the original spelling of untouched rules.
    def replace(match):
        for group in range(1, 5):
            value = match[group]
            if value is not None:
                value = re.sub(r'\\([0-9a-fA-F]{1,6})\s?|\\(.)',
                               lambda m: chr(int(m[1], 16)) if m[1] and 0 < int(m[1], 16) <= 0x10ffff
                               else m[2] or '\ufffd', value)
                prefix = text[max(0, match.start() - 32):match.start()]
                kind = 'css' if group == 4 or prefix.rstrip().lower().endswith('@import') else 'asset'
                replacement = change(value, base, kind)
                if replacement is not None:
                    start, end = match.span(group)
                    return text[match.start():start] + replacement + text[end:match.end()]
                break
        return match[0]

    return CSS_TOKEN.sub(replace, text)


def rewrite_written_markup(text, base, change):
    """Visit HTML inside literal document.write calls without running JavaScript."""
    controls = {'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t', 'v': '\v', '0': '\0'}

    def unescape_js(match):
        escaped = match[1]
        if escaped.startswith(('u', 'x')) and len(escaped) > 1:
            value = int(escaped[1:].strip('{}'), 16)
            return chr(value) if value <= 0x10ffff else match[0]
        if escaped in ('\r', '\n', '\r\n'):
            return ''
        return controls.get(escaped, escaped)

    def replace(match):
        literal = match['literal']
        markup = JS_ESCAPE.sub(unescape_js, literal[1:-1])
        if '<' not in markup:
            return match[0]
        rewritten = Markup(markup, base, change).render()
        if rewritten == markup:
            return match[0]
        start, stop = match.span('literal')
        return text[match.start():start] + json.dumps(rewritten) + text[stop:match.end()]

    return DOCUMENT_WRITE.sub(replace, text)


def script_urls(text, base, visit):
    for match in SCRIPT_URL.finditer(text):
        # A URL literal is a useful candidate without evaluating archived code.
        url = match[1]
        suffix = Path(url.partition('?')[0]).suffix.lower()
        kind = {'.css': 'css', '.js': 'script', '.mjs': 'script'}.get(suffix, 'asset')
        visit(url, base, kind)
    rewrite_written_markup(text, base, visit)


def srcset_urls(value, base, change):
    pos = 0
    pieces = []
    while pos < len(value):
        while pos < len(value) and (value[pos].isspace() or value[pos] == ','):
            pos += 1
        start = pos
        while pos < len(value) and not value[pos].isspace():
            pos += 1
        token = value[start:pos]
        url = token.rstrip(',')
        if url:
            replacement = change(url, base, 'image')
            if replacement is not None:
                pieces.append((start, start + len(url), replacement))
        if token and token == url:
            while pos < len(value) and value[pos] != ',':
                pos += 1
    for start, end, replacement in reversed(pieces):
        value = value[:start] + replacement + value[end:]
    return value


class Markup(HTMLParser):
    """Visit resource attributes and preserve the original spelling on replay."""

    def __init__(self, text, base, change, visit_scripts=False):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.change = change
        # In legacy HTML, a base tag can occur after an earlier reference.
        match = BASE.search(text)
        self.base = base
        if match:
            href = next(value for value in match.groups() if value is not None)
            self.base = normalize(unescape(href), base) or base
        self.codebase = self.base
        self.lines = [0] + [m.end() for m in re.finditer('\n', text)]
        self.edits = []
        self.style = False
        self.script = False
        self.visit_scripts = visit_scripts
        self.feed(text)
        self.close()

    def source_offset(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        rel = (attrs.get('rel') or '').lower().split()
        kinds = {'script': 'script', 'iframe': 'html', 'frame': 'html', 'img': 'image',
                 'input': 'image', 'embed': 'asset', 'audio': 'asset', 'video': 'asset',
                 'source': 'asset', 'track': 'asset'}
        if tag in ('object', 'applet'):
            codebase = attrs.get('codebase')
            self.codebase = urljoin(self.base, codebase.rstrip('/') + '/') if codebase else self.base
        raw = self.get_starttag_text()

        def attr(match):
            name = match[1].lower()
            value = unescape(next(v for v in match.groups()[2:] if v is not None))
            replacement = None
            if name == 'style':
                replacement = css_urls(value, self.base, self.change)
            elif name == 'srcdoc' and tag == 'iframe':
                replacement = Markup(value, self.base, self.change, self.visit_scripts).render()
            elif name in ('srcset', 'imagesrcset') and tag in ('img', 'source', 'link'):
                replacement = srcset_urls(value, self.base, self.change)
            elif name == 'archive' and tag in ('applet', 'object'):
                replacement = ','.join(self.change(v.strip(), self.codebase, 'asset') or v for v in value.split(','))
            elif tag == 'param' and name == 'value' and (attrs.get('name') or '').lower() in ('movie', 'src', 'url', 'archive', 'cabbase', 'filename'):
                replacement = self.change(value, self.codebase, 'asset')
            else:
                kind = None
                if name == 'src':
                    kind = kinds.get(tag)
                elif name in ('background', 'poster', 'lowsrc', 'dynsrc') or tag == 'img' and name in ('data-src', 'data-original', 'data-lazy-src'):
                    kind = 'image'
                elif tag == 'object' and name == 'data' or tag == 'applet' and name == 'code' and not attrs.get('archive'):
                    return self.attribute(match, self.change(value, self.codebase, 'asset'))
                elif name in ('href', 'xlink:href') and tag in ('image', 'use'):
                    kind = 'image'
                elif tag == 'link' and name == 'href':
                    if 'stylesheet' in rel:
                        kind = 'css'
                    elif set(rel) & {'icon', 'preload', 'modulepreload'}:
                        kind = {'style': 'css', 'script': 'script', 'image': 'image'}.get(attrs.get('as'), 'asset')
                    elif 'alternate' in rel and attrs.get('type') in ('application/rss+xml', 'application/atom+xml'):
                        kind = 'xml'
                if kind:
                    replacement = self.change(value, self.base, kind)
            return self.attribute(match, replacement if replacement != value else None)

        # Exclude the tag name so a conventional tag name cannot be read as an attribute.
        start = re.match(r'<[^\s/>]+', raw).end()
        modified = raw[:start] + ATTR.sub(attr, raw[start:])
        if modified != raw:
            offset = self.source_offset()
            self.edits.append((offset, offset + len(raw), modified))
        if tag == 'style':
            self.style = True
        elif tag == 'script':
            self.script = True

    @staticmethod
    def attribute(match, replacement):
        if replacement is None:
            return match[0]
        return match[1] + match[2] + '"' + escape(replacement, quote=True) + '"'

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == 'style':
            self.style = False
        elif tag == 'script':
            self.script = False
        elif tag in ('object', 'applet'):
            self.codebase = self.base

    def handle_data(self, data):
        if self.script and self.visit_scripts:
            script_urls(data, self.base, self.change)
        if self.style:
            result = css_urls(data, self.base, self.change)
            if result != data:
                pos = self.source_offset()
                self.edits.append((pos, pos + len(data), result))

    def render(self):
        chunks = []
        end = 0
        for start, stop, replacement in self.edits:
            chunks.extend((self.text[end:start], replacement))
            end = stop
        chunks.append(self.text[end:])
        return ''.join(chunks)


def decode_text(data, mime=''):
    charset = re.search(r'charset\s*=\s*["\']?([\w-]+)', mime, re.I)
    if not charset:
        charset = re.search(rb'charset\s*=\s*["\']?([\w-]+)', data[:4096], re.I)
    encoding = charset[1] if charset else None
    if isinstance(encoding, bytes):
        encoding = encoding.decode('ascii')
    for name in ('utf-8-sig' if data.startswith(b'\xef\xbb\xbf') else encoding, 'utf-8', 'windows-1252'):
        if name:
            try:
                return data.decode(name)
            except (UnicodeError, LookupError):
                pass
    return data.decode('windows-1252', errors='replace')


def inferred_url(relative):
    host, _, *components = Path(relative).parts
    name, separator, query = components[-1].partition(QUERY_SEPARATOR)
    components[-1] = name
    path = '/'.join('' if part == '%00' else part for part in components)
    return normalize(f'http://{host}/{path}' + ('?' + query if separator else ''))


def inferred_type(relative):
    name = Path(relative).name.partition(QUERY_SEPARATOR)[0]
    return CAPTURE_TYPES.get(Path(name).suffix.lower())


def compact_capture(relative, row):
    original = row['original_url']
    stored = {}
    if original != inferred_url(relative):
        stored['original_url'] = original
    if row.get('request_url', original) != original:
        stored['request_url'] = row['request_url']
    if row['content_type'] != inferred_type(relative):
        stored['content_type'] = row['content_type']
    if 'items' in row:  # Curated feeds have reconstruction bindings and pinned bytes.
        stored.update({key: row[key] for key in ('items', 'site', 'sha256')})
        if row.get('wayback_url', capture_url(row['capture'], original)) != capture_url(row['capture'], original):
            stored['wayback_url'] = row['wayback_url']
    return stored


class ExternalArchive:
    """Index loose response bodies by their requested and final full URLs."""

    def __init__(self, root, db=None):
        self.root = root.resolve()
        self.db = db
        self.records = defaultdict(list)
        self.files = {}
        self.manifest_path = self.root / MANIFEST
        self.manifest = self.load_manifest()
        self.locations = {}
        self.legacy = {}
        for relative, row in self.manifest.items():
            path = self.root / relative
            self.add(path, row)
            self.locations[capture_key(row)] = path
        for sidecar in sorted(self.root.glob(f'*/*/*{SIDECAR}')):
            if sidecar.relative_to(self.root).as_posix() in self.manifest:
                continue
            try:
                row = json.loads(sidecar.read_text())
                path = sidecar.with_name(row['file'])
                newer_path = self.locations.get(capture_key(row))
                if newer_path not in self.files:
                    self.add(path, row)
                self.legacy[sidecar] = path, row
            except (OSError, ValueError, TypeError, KeyError):
                # An interrupted write or a removed body does not prevent other
                # captures from loading. The downloader can recover the entry.
                continue

    def load_manifest(self):
        if self.manifest_path.exists():
            saved = json.loads(self.manifest_path.read_text())
            state = {}
            if self.db:
                state = {path: dict(site=site, requested_capture=anchor, bytes=size, sha256=digest)
                         for path, site, anchor, size, digest in self.db.execute('SELECT * FROM capture_state')}
            rows = {}
            for relative, metadata in saved.items():
                row = dict(state.get(relative, {}), **metadata)
                original = metadata.get('original_url') or inferred_url(relative)
                capture = Path(relative).parts[1]
                row.update(original_url=original, capture=capture)
                row.setdefault('content_type', inferred_type(relative))
                row.setdefault('wayback_url', capture_url(capture, original))
                rows[relative] = row
            return rows
        for name in LEGACY_INDEXES:
            try:
                old = json.loads((self.root / name).read_text())
            except FileNotFoundError:
                continue
            if all(isinstance(row, dict) for row in old.values()):
                return old
            if self.manifest_path.exists():
                return self.load_manifest()
            raise ValueError(f'Missing capture index for {name}')
        return {}

    def add(self, path, row):
        if path.resolve() != path or not path.is_relative_to(self.root):
            raise ValueError(f'External capture outside its directory: {path}')
        relative = path.relative_to(self.root)
        capture = row['capture']
        original = normalize(row['original_url'])
        if (len(relative.parts) < 3 or not original or not STAMP.fullmatch(capture)
                or relative.parts[:2] != (urlsplit(original).hostname, capture)):
            raise ValueError(f'Invalid external capture path: {path}')
        if not path.is_file():
            return
        instant(capture)
        if 'bytes' in row and path.stat().st_size != row['bytes']:
            return
        mime = row['content_type']
        if not mime or not re.fullmatch(r'[\x20-\x7e]+', mime):
            return
        record = dict(row, original_url=original, path=path)
        self.files[path] = record
        for url in {normalize(row['original_url']), normalize(row.get('request_url', row['original_url']))} - {None}:
            rows = self.records[url]
            rows[:] = [other for other in rows if other['path'] != path]
            rows.append(record)

    def register(self, path, row):
        relative = path.relative_to(self.root).as_posix()
        self.manifest[relative] = row
        self.locations[capture_key(row)] = path
        if self.db:
            self.record_download(relative, row)

    def record_download(self, relative, row):
        self.db.execute('INSERT OR REPLACE INTO capture_state VALUES (?,?,?,?,?)',
                        (relative, row['site'], row['requested_capture'], row['bytes'], row['sha256']))

    def write_manifest(self):
        if self.db:
            self.db.commit()
        stored = {path: compact_capture(path, row) for path, row in self.manifest.items()}
        atomic_write(self.manifest_path, (json.dumps(stored, indent=2, sort_keys=True) + '\n').encode())

    def migrate_indexes(self):
        legacy = [self.root / name for name in LEGACY_INDEXES if (self.root / name).exists()]
        if not legacy:
            return
        if not self.manifest_path.exists():
            for path, row in self.manifest.items():
                self.record_download(path, row)
            self.write_manifest()
        for path in legacy:
            path.unlink(missing_ok=True)

    def nearest(self, url, stamp, established_only=False):
        target = instant(stamp)
        entries = self.records.get(url, ())
        if established_only:
            entries = [row for row in entries if stamp in (row['capture'], row.get('requested_capture'))]
        return min(entries, key=lambda row: (abs(instant(row['capture']) - target), row['capture']), default=None)


class ArchiveRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        wayback_target(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Transient(Exception):
    pass


class TorConnectionFailure(Transient):
    pass


class Unavailable(Exception):
    pass


def wayback_target(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == 'https' and parsed.hostname == 'web.archive.org'
                and parsed.port in (None, 443) and parsed.username is None):
            return
    except ValueError:
        pass
    raise Unavailable('Redirect left Wayback')


def read_body(body, limit=None):
    if isinstance(body, Path):
        with body.open('rb') as stream:
            return stream.read(-1 if limit is None else limit)
    return body[:limit]


class WaybackCooldown:
    def __init__(self):
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.retry_at = 0

    def wait(self, next_request):
        while not self.stop.is_set():
            with self.lock:
                delay = max(next_request, self.retry_at) - time.monotonic()
            if delay <= 0:
                return
            self.stop.wait(delay)
        raise Transient('Download stopped')

    def defer(self, seconds):
        with self.lock:
            self.retry_at = max(self.retry_at, time.monotonic() + seconds)


class WaybackClient:
    def __init__(self, args, cooldown, port=None, scratch=None, control_dir=None):
        self.args = args
        self.cooldown = cooldown
        self.port = port
        self.body_path = scratch / f'{port}.body' if port is not None else None
        self.opener = build_opener(ArchiveRedirects()) if port is None else None
        self.next_request = 0
        self.cdx_retry_at = 0
        self.next_newnym = 0
        self.control_path = None
        if control_dir is not None:
            endpoint = control_dir / f'control-{port}.sock'
            cookie = control_dir / f'control-{port}.cookie'
            if endpoint.is_socket() and cookie.is_file():
                self.control_path = endpoint
                self.control_cookie = cookie

    def ready(self):
        self.cooldown.wait(self.next_request)
        self.next_request = time.monotonic() + self.args.delay

    def refresh_circuit(self):
        if self.control_path is None or self.cooldown.stop.is_set():
            return
        now = time.monotonic()
        with self.cooldown.lock:
            if now < max(self.next_newnym, self.cooldown.retry_at):
                return
        self.next_newnym = now + 10
        try:
            with self.control_cookie.open('rb') as source:
                cookie = source.read(33)
            if len(cookie) != 32:
                raise ValueError('Invalid Tor control cookie length')
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as control:
                control.settimeout(5)
                control.connect(str(self.control_path))
                with control.makefile('rwb') as stream:
                    for command in (b'AUTHENTICATE ' + cookie.hex().encode('ascii'), b'SIGNAL NEWNYM'):
                        stream.write(command + b'\r\n')
                        stream.flush()
                        if not stream.readline(8192).startswith(b'250 '):
                            raise ValueError('Tor rejected authentication or NEWNYM')
        except (OSError, ValueError) as error:
            print(f'Tor port {self.port}: NEWNYM failed ({error})', file=sys.stderr, flush=True)
        else:
            print(f'Tor port {self.port}: requested a fresh Tor circuit', flush=True)

    def direct_request(self, url, max_bytes):
        request = Request(url, headers={'User-Agent': 'archive-external-resource-backfill/1.0',
                                        'Accept-Encoding': 'identity'})
        with self.opener.open(request, timeout=self.args.timeout) as response:
            end = time.monotonic() + 2 * self.args.timeout
            chunks = []
            size = 0
            while chunk := response.read1(65536):
                size += len(chunk)
                if size > max_bytes:
                    raise Unavailable(f'Response exceeds {max_bytes} bytes')
                if time.monotonic() > end or self.cooldown.stop.is_set():
                    raise Transient('Response transfer interrupted or timed out')
                chunks.append(chunk)
            return response.url, response.headers, b''.join(chunks)

    def tor_request(self, url, max_bytes):
        headers_path = self.body_path.with_suffix('.headers')
        command = [
            'curl', '--disable', '--silent', '--show-error', '--globoff', '--path-as-is', '--proto', '=https',
            '--socks5-hostname', f'127.0.0.1:{self.port}', '--noproxy', '',
            '--connect-timeout', str(self.args.timeout), '--max-time', str(2 * self.args.timeout),
            '--max-filesize', str(max_bytes), '--user-agent', 'archive-external-resource-backfill/1.0',
            '--header', 'Accept-Encoding: identity', '--dump-header', str(headers_path),
            '--output', str(self.body_path), '--write-out', '%{http_code}',
        ]
        for hop in range(11):
            wayback_target(url)
            if hop:
                self.ready()
            self.body_path.unlink(missing_ok=True)
            result = subprocess.run([*command, '--', url], capture_output=True)
            if result.returncode == 63:
                raise Unavailable(f'Response exceeds {max_bytes} bytes')
            if result.returncode:
                message = result.stderr.decode('utf-8', errors='replace').strip()
                error = TorConnectionFailure if result.returncode in (7, 97) else Transient
                raise error(f'Tor port {self.port}: {message or result.returncode}')
            header_blocks = re.split(rb'(?m)^HTTP/[^\r\n]+\r?\n', headers_path.read_bytes())
            headers = BytesHeaderParser().parsebytes(header_blocks[-1])
            status = int(result.stdout)
            if status in (301, 302, 303, 307, 308) and headers.get('Location'):
                url = urljoin(url, headers['Location'])
                continue
            if not 200 <= status < 300:
                raise HTTPError(url, status, '', headers, None)
            self.body_path.touch(exist_ok=True)
            if self.body_path.stat().st_size > max_bytes:
                raise Unavailable(f'Response exceeds {max_bytes} bytes')
            return url, headers, self.body_path
        raise Transient('Too many Wayback redirects')

    def request(self, url, max_bytes, attempts=None):
        attempts = self.args.retries if attempts is None else attempts
        for attempt in range(attempts):
            self.ready()
            retry_after = 0
            rate_limited = False
            failure = Transient
            try:
                transfer = self.direct_request if self.port is None else self.tor_request
                final, headers, body = transfer(url, max_bytes)
                if WAYBACK_ERROR.search(read_body(body, 4096)):
                    raise Transient('Wayback returned an error page')
                return final, headers, body
            except HTTPError as error:
                if error.code in (404, 410, 451):
                    raise Unavailable(f'HTTP {error.code}') from error
                reason = f'HTTP {error.code}'
                rate_limited = error.code == 429
                header = error.headers.get('Retry-After', '')
                if header.isdecimal():
                    retry_after = int(header)
                elif header:
                    try:
                        retry_after = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
                    except (ValueError, TypeError):
                        pass
            except (OSError, HTTPException, Transient) as error:
                reason = str(error)
                if isinstance(error, TorConnectionFailure):
                    failure = TorConnectionFailure
            # Do not hammer the service after a rate limit, including for the next URL.
            backoff = max(retry_after, min(2 ** attempt, 30))
            self.next_request = max(self.next_request, time.monotonic() + backoff)
            if rate_limited or retry_after > 0:
                self.cooldown.defer(max(backoff, 30) if rate_limited and retry_after <= 0 else backoff)
        raise failure(reason)

    def cdx_nearest(self, url, stamp):
        if time.monotonic() < self.cdx_retry_at:
            return [], [Transient('CDX temporarily unavailable')]
        candidates = set()
        errors = []
        for bound, limit in (('to', '-20'), ('from', '20')):
            params = {'url': url, 'matchType': 'exact', 'output': 'json',
                      'fl': 'timestamp,original', 'filter': 'statuscode:(2[0-9][0-9]|30[1278])',
                      bound: stamp, 'limit': limit}
            try:
                _, _, payload = self.request(WAYBACK + '/cdx/search/cdx?' + urlencode(params), 2_000_000)
                body = read_body(payload)
                rows = json.loads(body) if body.strip() else []
                if not isinstance(rows, list) or rows and rows[0] != ['timestamp', 'original']:
                    raise ValueError('Unexpected CDX response')
                for capture, original in rows[1:]:
                    if STAMP.fullmatch(capture) and (original := normalize(original)) and same_resource(url, original):
                        instant(capture)
                        candidates.add((capture, original))
            except (Transient, Unavailable, ValueError, IndexError, TypeError) as error:
                errors.append(error)
        if len(errors) == 2:
            self.cdx_retry_at = time.monotonic() + 30
        target = instant(stamp)
        return sorted(candidates, key=lambda pair: (abs(instant(pair[0]) - target), pair[0], pair[1] != url)), errors

    def fetch(self, url, stamp, kind):
        candidates, errors = self.cdx_nearest(url, stamp)
        last_replay_error = None
        # Identity replay can still find a capture when CDX is unavailable, or
        # when only the archived redirect/revisit record can be replayed.
        for capture, original in dict.fromkeys(candidates + [(stamp, url)]):
            try:
                fetched, headers, body = self.request(capture_url(capture, original), self.args.max_bytes)
                resolved = replay_parts(fetched)
                if not resolved:
                    raise Transient('Missing archive capture timestamp')
                capture, final = resolved
                final = normalize(final)
                if headers.get('Memento-Datetime'):
                    capture = parsedate_to_datetime(headers['Memento-Datetime']).astimezone(timezone.utc).strftime('%Y%m%d%H%M%S')
                instant(capture)
                if not final:
                    raise Transient('Missing original resource URL')
                prefix = read_body(body, 4096)
                if not prefix and not headers.get('Memento-Datetime'):
                    raise Transient('Empty response without a capture header')
                mime = response_type(headers.get('Content-Type', ''), final, kind, prefix)
                return capture, final, fetched, mime, body
            except Unavailable:
                last_replay_error = None
            except (Transient, ValueError, TypeError) as error:
                last_replay_error = error
                errors.append(error)
        if errors:
            reason = '; '.join(dict.fromkeys(map(str, errors)))
            if isinstance(last_replay_error, TorConnectionFailure):
                self.refresh_circuit()
                raise TorConnectionFailure(reason)
            raise Transient(reason)
        raise Unavailable('No usable Wayback response')


def response_type(mime, url, kind, body):
    # Archived converters sometimes say text/html even when they sent JavaScript.
    if kind in ('script', 'css', 'image') and HTML_START.match(body[:4096]):
        raise Unavailable(f'HTML page in place of expected {kind}')
    if kind in ('script', 'css'):
        safe_type = {'script': 'application/javascript', 'css': 'text/css'}[kind]
        charset = re.search(r'charset\s*=\s*([\w-]+)', mime, re.I)
        return safe_type + ('; charset=' + charset[1] if charset else '')
    return mime or mimetypes.guess_type(urlsplit(url).path)[0] or 'application/octet-stream'


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.external-', delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def capture_key(row):
    return row['capture'], row['original_url'], row.get('request_url', row['original_url'])


def portable_component(value):
    encoded = quote(value, safe="!$&'()+,;=@%-._~") or '%00'
    trimmed = encoded.rstrip('.')
    encoded = trimmed + '%2E' * (len(encoded) - len(trimmed))
    if WINDOWS_DEVICE.match(encoded) or encoded.casefold() == '.git':
        encoded = f'%{ord(encoded[0]):02X}' + encoded[1:]
    return encoded


def path_available(root, path):
    if len(os.fsencode(path)) >= 4096:
        return False
    components = path.relative_to(root).parts
    current = root
    for index, component in enumerate(components):
        match = next((entry for entry in current.iterdir() if entry.name.casefold() == component.casefold()), None)
        if match is None:
            return True
        if index == len(components) - 1 or match.name != component or match.is_symlink() or not match.is_dir():
            return False
        current = match
    return False


def capture_path(archive, row):
    existing = archive.locations.get(capture_key(row))
    if existing is not None:
        relative = existing.relative_to(archive.root).as_posix()
        return existing, archive.manifest[relative].get('hashed', [])

    original = urlsplit(row['original_url'])
    directory = archive.root / original.hostname / row['capture']
    components = original.path.removeprefix('/').split('/')
    if not components[-1]:
        mime = row['content_type'].split(';', 1)[0]
        components[-1] = 'index' + (mimetypes.guess_extension(mime) or '')

    names = [portable_component(component) for component in components]
    hashed = []
    extension = re.search(r'\.[a-zA-Z0-9]{1,12}$', names[-1])
    extension = extension[0] if extension else ''
    for index, name in enumerate(names):
        if len(name) > NAME_LIMIT:
            suffix = extension if index == len(names) - 1 else ''
            names[index] = '~' + hashlib.sha256(components[index].encode()).hexdigest() + suffix
            hashed = ['path']

    if original.query:
        query = portable_component(original.query)
        if len(names[-1] + QUERY_SEPARATOR + query) > NAME_LIMIT and len(query) > 64:
            query = hashlib.sha256(original.query.encode()).hexdigest()
            hashed.append('query')
        if len(names[-1] + QUERY_SEPARATOR + query) > NAME_LIMIT:
            names[-1] = '~' + hashlib.sha256(components[-1].encode()).hexdigest() + extension
            if 'path' not in hashed:
                hashed.append('path')
        names[-1] += QUERY_SEPARATOR + query

    path = directory.joinpath(*names)
    if path_available(archive.root, path):
        return path, hashed

    digest = hashlib.sha256(json.dumps(capture_key(row)).encode()).hexdigest()
    for folder in (path.parent, directory):
        path = folder / ('~' + digest + extension)
        if path_available(archive.root, path):
            return path, ['url']
    raise Unavailable(f'No portable destination for {row["original_url"]}')


def save_capture(archive, url, stamp, kind, referring_page, site, result):
    capture, original, fetched, mime, payload = result
    body = read_body(payload)
    row = {'request_url': url, 'original_url': original, 'wayback_url': fetched,
           'capture': capture, 'requested_capture': stamp, 'content_type': mime, 'kind': kind,
           'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(),
           'site': site, 'referring_page': referring_page}
    path, hashed = capture_path(archive, row)
    if hashed:
        row['hashed'] = hashed
    if path.resolve() != path:
        raise Unavailable(f'External capture destination contains a symlink: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    archive.register(path, row)
    archive.write_manifest()
    atomic_write(path, body)
    archive.add(path, row)
    return archive.files[path]


def migrate_layout(db, archive):
    count = 0
    for sidecar, (old, legacy) in archive.legacy.items():
        row = {key: value for key, value in legacy.items() if key != 'file'}
        path, hashed = capture_path(archive, row)
        if hashed:
            row['hashed'] = hashed
        if path.resolve() != path or old.resolve() != old or not old.is_relative_to(archive.root):
            raise ValueError(f'Unsafe external capture migration: {old} -> {path}')
        body = (old if old.is_file() else path).read_bytes()
        if len(body) != row['bytes'] or hashlib.sha256(body).hexdigest() != row['sha256']:
            raise ValueError(f'External capture failed checksum verification: {old}')
        if path != old:
            path.parent.mkdir(parents=True, exist_ok=True)
        relative = path.relative_to(archive.root).as_posix()
        current = archive.manifest.get(relative)
        if current is not None and compact_capture(relative, current) != compact_capture(relative, row):
            raise ValueError(f'Conflicting migration metadata: {path}')
        if current is None:
            archive.register(path, row)
            archive.write_manifest()
        if path != old and not path.is_file():
            atomic_write(path, body)
        if path != old and path.read_bytes() != body:
            raise ValueError(f'Migration destination differs from source: {path}')
        previous = old.relative_to(archive.root).as_posix()
        with db:
            db.execute('UPDATE jobs SET detail=? WHERE status=\'saved\' AND detail=?', (relative, previous))
            db.execute('DELETE FROM sources WHERE path IN (?, ?)', (previous, 'external:' + previous))
        if path != old:
            old.unlink(missing_ok=True)
        sidecar.unlink()
        count += 1
    print(f'Migrated {count} external captures.')


SCHEMA = """
CREATE TABLE IF NOT EXISTS capture_state (
    path TEXT PRIMARY KEY, site TEXT NOT NULL, anchor TEXT NOT NULL,
    bytes INTEGER NOT NULL, sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
    path TEXT, site TEXT, mtime INTEGER, size INTEGER, PRIMARY KEY(path, site)
);
CREATE TABLE IF NOT EXISTS jobs (
    site TEXT, url TEXT, anchor TEXT, kind TEXT, referrer TEXT,
    status TEXT DEFAULT 'pending', last_run INTEGER DEFAULT 0, detail TEXT DEFAULT '',
    PRIMARY KEY(site, url, anchor)
);
CREATE INDEX IF NOT EXISTS job_status ON jobs(status, last_run);
"""


def discover(db, root, file, site, stamp, record=None):
    relative = file.relative_to(root)
    stat = file.stat()
    source = ('external:' if record is not None else '') + relative.as_posix(), site
    if record:
        original = record['original_url']
        mime = record['content_type']
    else:
        host = relative.parts[0]
        path = '/'.join(relative.parts[2:])
        if path.endswith('/index.html') and '?' in path:
            path = path[:-len('/index.html')]
        original = normalize(f'http://{host}/{path}')
        mime = ''
        if not original:
            return 0
    suffix = Path(urlsplit(original).path).suffix.lower()
    content_type = mime.split(';', 1)[0].lower()
    css = suffix == '.css' or content_type == 'text/css'
    javascript = content_type in ('application/javascript', 'text/javascript') or suffix in ('.js', '.mjs')
    if javascript:
        # Revisit cached scripts when introducing document.write discovery.
        source = ('javascript-markup:' + source[0], site)
    if db.execute('SELECT mtime, size FROM sources WHERE path=? AND site=?', source).fetchone() == (stat.st_mtime_ns, stat.st_size):
        return 0
    html = not javascript and (content_type in ('text/html', 'application/xhtml+xml', 'image/svg+xml') or suffix in HTML_SUFFIXES)
    if not css and not html and not javascript and not suffix:
        with file.open('rb') as body:
            html = bool(HTML_START.match(body.read(4096)))
    added = 0
    if css or html or javascript:
        text = decode_text(file.read_bytes(), mime)
        origin = urlsplit(original).netloc

        def visit(value, base, kind):
            nonlocal added
            url = normalize(value, base)
            if url and (record or not same_host(urlsplit(url).netloc, origin)):
                cursor = db.execute('INSERT OR IGNORE INTO jobs (site,url,anchor,kind,referrer) VALUES (?,?,?,?,?)',
                                    (site, url, stamp, kind, original))
                added += cursor.rowcount

        if css:
            css_urls(text, original, visit)
        elif javascript:
            script_urls(text, original, visit)
        else:
            Markup(text, original, visit, visit_scripts=True)
    db.execute('INSERT OR REPLACE INTO sources VALUES (?,?,?,?)', (*source, stat.st_mtime_ns, stat.st_size))
    return added


def scan(db, archive, sites, root):
    for host in sorted(root.iterdir()):
        if not host.is_dir() or host.name.startswith('.') or '.' not in host.name:
            continue
        for directory in sorted(host.iterdir()):
            if not directory.is_dir() or not STAMP.fullmatch(directory.name):
                continue
            try:
                instant(directory.name)
            except ValueError:
                continue
            for file in directory.rglob('*'):
                if not file.is_file():
                    continue
                file = file.resolve()
                if not file.is_relative_to(root):
                    continue
                record = archive.files.get(file)
                if record is None and (file.name.endswith(SIDECAR) or file.name.startswith('.external-')):
                    continue
                site = record.get('site', host.name) if record else host.name
                if not sites or site.removeprefix('www.') in sites:
                    try:
                        discover(db, root, file, site, directory.name, record)
                    except (OSError, ValueError) as error:
                        print(f'Could not scan {file.relative_to(root)}: {error}', file=sys.stderr)
    db.commit()


def download(db, archive, args):
    site_sql = ''
    site_values = ()
    if args.site:
        aliases = sorted(set(args.site) | {'www.' + site for site in args.site})
        site_sql = ' AND site IN (' + ','.join('?' for _ in aliases) + ')'
        site_values = tuple(aliases)
    if args.retry_missing and not args.dry_run:
        db.execute("UPDATE jobs SET status='pending' WHERE status='missing'" + site_sql, site_values)
        db.commit()
    counts = lambda: dict(db.execute("SELECT status,COUNT(*) FROM jobs WHERE 1=1" + site_sql + " GROUP BY status", site_values))
    initial = counts()
    print('Discovered:', initial, flush=True)
    if args.dry_run:
        return
    run = time.time_ns()
    statuses = ('pending', 'retry', 'saved') if args.check_saved else ('pending', 'retry')
    query = ('SELECT rowid,site,url,anchor,kind,referrer FROM jobs WHERE rowid>? AND status IN ('
             + ','.join('?' for _ in statuses) + ')' + site_sql + ' ORDER BY rowid LIMIT 1')
    total = sum(initial.get(status, 0) for status in statuses)
    retries = []

    def cached(url, stamp):
        saved = archive.nearest(url, stamp, established_only=True)
        if saved and args.check_saved and hashlib.sha256(saved['path'].read_bytes()).hexdigest() != saved.get('sha256'):
            return None
        return saved

    def finish(job, number, attempt, saved=None, future=None, client=None):
        nonlocal total
        rowid, site, url, stamp, kind, referrer = job
        status = 'saved'
        retry_note = ''
        try:
            if future is not None:
                # Another queued job may have resolved this same capture while we fetched.
                saved = cached(url, stamp) or save_capture(archive, url, stamp, kind, referrer, site, future.result())
            total += discover(db, archive.root, saved['path'], site, saved['capture'], saved)
            detail = str(saved['path'].relative_to(archive.root))
        except Unavailable as error:
            status, detail = 'missing', str(error)
        except Transient as error:
            status, detail = 'retry', str(error)
            if attempt < args.job_attempts:
                delay = args.retry_delay * attempt
                failed_port = client.port if isinstance(error, TorConnectionFailure) else None
                heappush(retries, (time.monotonic() + delay, number, job, attempt + 1, failed_port))
                retry_note = f' (next attempt in {delay:g}s)'
        db.execute('UPDATE jobs SET status=?, detail=?, last_run=? WHERE rowid=?', (status, detail, run, rowid))
        db.commit()
        count = total if args.limit is None else min(args.limit, total)
        print(f'{number}/{count} (attempt {attempt}/{args.job_attempts}) {status} {stamp} {url} [{detail}]{retry_note}',
              flush=True)

    cooldown = WaybackCooldown()
    control_dir = None
    if args.tor_newnym:
        try:
            properties = args.tor_config_dir.stat()
            if properties.st_uid != os.getuid() or properties.st_mode & 0o022:
                raise ValueError('directory must be user-owned and writable only by its owner')
            control_dir = args.tor_config_dir
        except (OSError, ValueError) as error:
            print(f'Tor control unavailable in {args.tor_config_dir} ({error})', file=sys.stderr, flush=True)
    with tempfile.TemporaryDirectory(prefix='external-resource-fetch-') as scratch:
        ports = args.tor_ports or [None]
        free = deque(WaybackClient(args, cooldown, port, Path(scratch), control_dir) for port in ports)
        if control_dir is not None:
            missing = sum(client.control_path is None for client in free)
            if missing:
                print(f'Tor control socket or cookie absent for {missing}/{len(ports)} ports in {control_dir}',
                      file=sys.stderr, flush=True)
        pool = ThreadPoolExecutor(max_workers=len(ports))
        pending = {}
        cursor = scheduled = 0
        try:
            while True:
                while free:
                    if retries and retries[0][0] <= time.monotonic():
                        _, number, job, attempt, failed_port = heappop(retries)
                    else:
                        if args.limit is not None and scheduled >= args.limit:
                            break
                        job = db.execute(query, (cursor, *statuses, *site_values)).fetchone()
                        if not job:
                            break
                        cursor = job[0]
                        scheduled += 1
                        number = scheduled
                        attempt, failed_port = 1, None
                    _, _, url, stamp, kind, _ = job
                    saved = cached(url, stamp)
                    if saved:
                        finish(job, number, attempt, saved=saved)
                        continue
                    client = free.popleft()
                    if free and failed_port is not None and client.port == failed_port:
                        free.append(client)
                        client = free.popleft()
                    pending[pool.submit(client.fetch, url, stamp, kind)] = (job, client, number, attempt)
                if not pending:
                    if not retries:
                        break
                    cooldown.wait(retries[0][0])
                    continue
                timeout = max(0, retries[0][0] - time.monotonic()) if free and retries else None
                done, _ = wait(pending, timeout=timeout, return_when=FIRST_COMPLETED)
                for future in done:
                    job, client, number, attempt = pending.pop(future)
                    finish(job, number, attempt, future=future, client=client)
                    if client.body_path is not None:
                        client.body_path.unlink(missing_ok=True)
                    free.append(client)
        finally:
            cooldown.stop.set()
            pool.shutdown(cancel_futures=True)
    print('Remaining and completed:', counts(), flush=True)


def parse_ports(value):
    ports = set()
    for item in value.split(','):
        match = re.fullmatch(r'(\d{1,5})(?:-(\d{1,5}))?', item.strip())
        if not match:
            raise argparse.ArgumentTypeError('Use SOCKS ports or ranges, e.g. 9051,9053-9060.')
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= 65535:
            raise argparse.ArgumentTypeError('SOCKS ports must be in 1–65535 and ranges must be ascending.')
        ports.update(range(first, last + 1))
    return sorted(ports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=Path(__file__).resolve().parent,
                        help='Source archive to scan (default: this script’s directory).')
    parser.add_argument('--external-dump', type=Path, metavar='DIR',
                        help='Destination for downloaded resources and resume state (default: sibling DUMP-external).')
    parser.add_argument('--site', action='append', metavar='DOMAIN', help='Scan and download for this site. Repeat to select multiple sites.')
    parser.add_argument('--dry-run', action='store_true', help='Scan and persist the queue without network requests.')
    parser.add_argument('--limit', type=int, help='Maximum queued jobs to process this run.')
    parser.add_argument('--tor-ports', type=parse_ports, metavar='PORTS',
                        help='Use existing Tor SOCKS ports in parallel, e.g. 9051-9150 (requires curl).')
    parser.add_argument('--tor-newnym', action='store_true',
                        help='Request a fresh Tor circuit after a failed SOCKS connection using local Tor control sockets.')
    parser.add_argument('--tor-config-dir', type=Path, default=Path.home() / 'etc/tor', metavar='DIR',
                        help='Directory containing the Tor control sockets and cookies (default: %(default)s).')
    parser.add_argument('--timeout', type=float, default=20, help='Wayback request timeout in seconds (default: 20).')
    parser.add_argument('--delay', type=float, default=0.75, help='Minimum seconds between requests per worker (default: 0.75).')
    parser.add_argument('--retries', type=int, default=3, help='Attempts per Wayback request (default: 3).')
    parser.add_argument('--job-attempts', type=int, default=3,
                        help='Total attempts per resource after transient failures (default: %(default)s).')
    parser.add_argument('--retry-delay', type=float, default=30,
                        help='Delay in seconds multiplied by the number of failed attempts (default: %(default)s).')
    parser.add_argument('--max-bytes', type=int, default=64 * 1024 * 1024, help='Maximum bytes per resource (default: 64 MiB).')
    parser.add_argument('--retry-missing', action='store_true', help='Requeue URLs previously reported as unavailable.')
    parser.add_argument('--check-saved', action='store_true', help='Recheck saved jobs and repair missing local files.')
    parser.add_argument('--migrate-layout', action='store_true',
                        help='Convert legacy sidecars in --external-dump or --dump offline, then exit.')
    args = parser.parse_args()
    if (not math.isfinite(args.timeout) or not math.isfinite(args.delay) or args.timeout <= 0
            or args.delay < 0 or args.retries < 1 or args.max_bytes < 1 or args.limit is not None and args.limit < 0):
        parser.error('Timeout, retries and max-bytes must be positive, and delay and limit non-negative.')
    if args.job_attempts < 1 or not math.isfinite(args.retry_delay) or args.retry_delay < 0:
        parser.error('--job-attempts must be positive and --retry-delay finite and non-negative.')
    if args.tor_newnym and not args.tor_ports:
        parser.error('--tor-newnym requires --tor-ports.')
    args.tor_config_dir = args.tor_config_dir.expanduser()
    if args.tor_ports and not (args.dry_run or args.migrate_layout) and not shutil.which('curl'):
        parser.error('--tor-ports requires curl.')
    args.site = {site.lower().rstrip('.').removeprefix('www.') for site in args.site or ()}
    root = args.dump.expanduser().resolve()
    if not root.is_dir():
        parser.error(f'Dump directory does not exist: {root}')
    external_root = args.external_dump or (root if args.migrate_layout else default_external_root(root))
    external_root = external_root.expanduser().resolve()
    external_root.mkdir(parents=True, exist_ok=True)
    state = external_root / QUEUE_STATE
    with state.with_suffix('.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another external resource downloader is using this dump.')
        try:
            with sqlite3.connect(state) as db:
                db.executescript(SCHEMA)
                archive = ExternalArchive(external_root, db)
                archive.migrate_indexes()
                if args.migrate_layout:
                    migrate_layout(db, archive)
                    return 0
                scan(db, archive, args.site, root)
                if root != external_root:
                    scan(db, archive, args.site, external_root)
                download(db, archive, args)
        except KeyboardInterrupt:
            print('Stopped. Run the same command to resume.', file=sys.stderr)
            return 130
    return 0


if __name__ == '__main__':
    sys.exit(main())
