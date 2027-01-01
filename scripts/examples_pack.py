"""Makes what is made of the sources in examples/ and packs it for the site. Needs Poppler and Pillow, which the build of the site does not.

    python3 scripts/examples_pack.py PROGRAM pdfblood-examples-VERSION.tar.gz [FOLDER]

It runs the commands of every about.json with PROGRAM, draws each page of the PDFs in two sizes and fails when pages or bytes are not those
of about.json. The archive is kept beside the release and given to the build of the site by hand; scripts/site.sh checks its sum. It holds no
sources, only their sums, by which the build of the site knows that it belongs to them. The same program, sources, Poppler and Pillow give the same file.
FOLDER gets a copy of sources and files together, to look at.
"""
import gzip
import hashlib
import io
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile

from PIL import Image

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'
# The long edge in dots: for large windows, and for phones and covers.
LARGE, SMALL = 1600, 800


def sources(folder):
    """The files that a person or the annual report's own script wrote, by their names: all but what the commands make."""
    about = json.loads((folder / 'about.json').read_text())
    made = {about['file'], about.get('also', {}).get('file'), 'redact.txt'}
    for one in about['made']:
        words = shlex.split(one['command'])
        made |= {words[i + 1] for i, word in enumerate(words) if word in ('-o', '>')}
    names = [path.relative_to(folder).as_posix() for path in sorted(folder.rglob('*')) if path.is_file()]
    return [name for name in names if name not in made and not name.startswith('pages/')]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def make(program, folder, about):
    for one in about['made']:
        words, target = shlex.split(one['command']), None
        if '>' in words:
            at = words.index('>')
            words, target = words[:at], folder / words[at + 1]
        if words[0] != 'pdfblood':
            raise SystemExit(f'{folder.name}: a command of another program')
        done = subprocess.run([program, *words[1:]], cwd=folder, capture_output=True)
        if done.returncode:
            raise SystemExit(f'{folder.name}: status {done.returncode} from {one["command"]}\n{done.stderr.decode()}')
        if target:
            target.write_bytes(done.stdout)
        if words[1] == 'redact':
            (folder / 'redact.txt').write_bytes(done.stderr)


def draw(folder, file, prefix):
    """Each page as two pictures, and their sizes for the page of the site."""
    with tempfile.TemporaryDirectory() as place:
        subprocess.run(['pdftoppm', '-png', '-scale-to', str(2 * LARGE), str(folder / file), place + '/page'], check=True)
        pages = sorted(Path(place).glob('*.png'))
        for number, path in enumerate(pages, 1):
            page = Image.open(path).convert('RGB')
            # The last row and column of dots are only in part on the page, and mixed with white.
            page = page.crop((0, 0, page.width - 2, page.height - 2))
            one = {'name': f'{prefix}-{number:02}.webp'}
            for size, edge in (('large', LARGE), ('small', SMALL)):
                scale = edge / max(page.size)
                picture = page.resize((round(page.width * scale), round(page.height * scale)), Image.Resampling.LANCZOS)
                (folder / 'pages' / size).mkdir(parents=True, exist_ok=True)
                picture.save(folder / 'pages' / size / one['name'], quality=80, method=6)
                one[size] = picture.size
            yield one


def pack(program, out, keep=None):
    files, known = {}, {}
    with tempfile.TemporaryDirectory() as place:
        for about_file in sorted(EXAMPLES.glob('*/about.json')):
            name, origin, folder = about_file.parent.name, about_file.parent, Path(place, about_file.parent.name)
            own = sources(origin)
            for file in own:
                (folder / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(origin / file, folder / file)
            about = json.loads(about_file.read_text())
            make(program, folder, about)
            pages = []
            for one, prefix in [(about, 'page'), (about.get('also'), None)]:
                if not one:
                    continue
                drawn = list(draw(folder, one['file'], prefix or Path(one['file']).stem.removeprefix(Path(about['file']).stem + '-')))
                if (len(drawn), (folder / one['file']).stat().st_size) != (one['pages'], one['bytes']):
                    raise SystemExit(f'{name}/{one["file"]}: {len(drawn)} pages and {(folder / one["file"]).stat().st_size} bytes, not as about.json says')
                pages += drawn
            # The times in about.json may be measured again without new files.
            known[name] = {'sources': {file: digest((origin / file).read_bytes()) for file in own if file != 'about.json'}, 'pages': pages}
            for path in sorted(folder.rglob('*')):
                file = path.relative_to(folder).as_posix()
                if path.is_file() and file not in own:
                    files[f'{name}/{file}'] = path.read_bytes()
            print(f'{name}: {len(pages)} pages', file=sys.stderr)
        if keep:
            shutil.copytree(place, keep, dirs_exist_ok=True)
    files['examples.json'] = (json.dumps(known, separators=(',', ':')) + '\n').encode()
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o644
            tar.addfile(info, io.BytesIO(data))
    Path(out).write_bytes(gzip.compress(held.getvalue(), 9, mtime=0))
    print(f'{digest(Path(out).read_bytes())}  {out}')


if __name__ == '__main__':
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    pack(str(Path(sys.argv[1]).resolve()), *sys.argv[2:])
