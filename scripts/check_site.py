"""Check the exact folder that will be served, without contacting Cloudflare."""
import gzip
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

root = Path('build/site')
domain = 'https://pdfblood.com/'
config = json.loads(Path('site/wrangler.jsonc').read_text())
assert config['name'] == 'pdfblood' and config['routes'] == [{'pattern': 'pdfblood.com', 'custom_domain': True}]
assert (Path('site') / config['assets']['directory']).resolve() == root.resolve()
assert config['assets']['html_handling'] == 'force-trailing-slash'
headers = (root / '_headers').read_text()
for rule in ("default-src 'none'", "connect-src 'self'", "frame-ancestors 'none'", "'wasm-unsafe-eval'", 'Permissions-Policy:'):
    assert rule in headers, rule
assert "'unsafe-inline'" not in headers and "'unsafe-eval'" not in headers
assert domain + 'sitemap.xml' in (root / 'robots.txt').read_text()
for path in root.rglob('*'):
    assert not path.is_symlink() and path.stat().st_size <= 25_000_000, path
    assert path.suffix not in ('.sh', '.py', '.jsonc'), path
for internal in ('README.md', 'FONTS.md'):
    assert not (root / internal).exists(), f'Internal file in deployment: {internal}'
assert (root / 'engine/pdfblood.wasm').read_bytes()[:4] == b'\0asm'
urls = [e.text for e in ElementTree.parse(root / 'sitemap.xml').iterfind('.//{*}loc')]
assert sorted(urls) == sorted(domain + p.relative_to(root).as_posix().removesuffix('index.html')
                              for p in root.rglob('index.html'))
manifest = json.loads((root / 'sw.js').read_text().splitlines()[1].split(' = ')[1])
assert all(url.removeprefix(domain[:-1]) in manifest for url in urls)


class Page(HTMLParser):
    def handle_starttag(self, tag, attrs):
        info = dict(attrs)
        assert not any(key.startswith('on') or key == 'style' for key in info), info
        for key in ('href', 'src'):
            if key not in info:
                continue
            target = urljoin(url, info[key])
            if not target.startswith(domain):
                assert tag == 'a' and (url == domain or url.startswith(domain + 'docs/')), target
                continue
            path = root / urlsplit(target).path.lstrip('/')
            assert path.is_file() or (path / 'index.html').is_file(), path


def compressed(path):
    return len(gzip.compress(path.read_bytes()))


sizes = []
for url in urls:
    assert url.startswith(domain) and url.endswith('/'), url
    path = root / url.removeprefix(domain) / 'index.html'
    text = path.read_text()
    Page().feed(text)
    assert ('<body class="paper' in text) == (url != domain), url
    if url.startswith(domain + 'docs/'):
        anchors = set(re.findall(r' id="([^"]+)"', text))
        assert not set(re.findall(r'href="#([^"]+)"', text)) - anchors, url
    assert f'rel="canonical" href="{url}"' in text and f'property="og:url" content="{url}"' in text
    assert f'property="og:image" content="{domain}share.png"' in text
    if url == domain:
        front = ['style.css', 'intake.js', 'ink.js', 'page.js', 'motion.js', 'press.js',
                 'invoice.png', 'mark.svg', 'b.svg', 'grain.svg']
        total = sum(map(compressed, [path, *(root / name for name in front), *(root / 'fonts').glob('*.woff2')]))
        assert total <= 200_000, total
        print(f'Home page {total:,} bytes gzip before the offline download')
        assert 'href="tools/">Online tools' in text and 'href="tools/">Use it online' in text
    if url in (domain, domain + 'tools/', domain + 'es/herramientas/'):
        directory = text.split('class="tool-list"')[1].split('</nav>')[0]
        links = [urljoin(url, href) for href in re.findall(r'href="([^"]+)"', directory)]
        lang = url.endswith('/es/herramientas/')
        expected = [u for u in urls if u.startswith(domain + 'es/') == lang and
                    u not in (domain, domain + 'tools/', domain + 'es/herramientas/') and not u.startswith(domain + 'docs/')]
        assert sorted(links) == sorted(expected), url
    if url == domain or url.startswith(domain + 'docs/'):
        continue
    for lang in ('en', 'es'):
        alternate = re.search(f'hreflang="{lang}" href="([^"]+)"', text)[1]
        assert alternate in urls
        translation = (root / alternate.removeprefix(domain) / 'index.html').read_text()
        assert f'lang="{lang}"' in translation and f'href="{url}"' in translation
    if url in (domain + 'tools/', domain + 'es/herramientas/'):
        continue
    assert json.loads(re.search(r'application/ld\+json">(.+?)</script>', text)[1])['url'] == url
    assets = [root / name for name in ('style.css', 'tools.css', 'tools.js', 'proofs.js', 'sw.js', 'grain.svg', 'mark.svg', 'b.svg')]
    sizes.append(sum(map(compressed, [path, *assets, *(root / 'fonts').glob('*.woff2')])))
assert max(sizes) <= 200_000, max(sizes)
print(f'{len(sizes)} tool pages, up to {max(sizes):,} bytes gzip before the offline download')
