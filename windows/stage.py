"""Allowlisted app files plus the pinned official Windows embeddable Python."""
import hashlib
from pathlib import Path
import shutil
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
dest = root/'build/winpayload'
archive = Path(sys.argv[1])
if hashlib.sha256(archive.read_bytes()).hexdigest() != '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964':
    raise SystemExit('Python archive digest mismatch')
dest.mkdir(parents=True)
with zipfile.ZipFile(archive) as z:
    z.extractall(dest/'python')
for name in '''desktop/desktop_observe.py behavior.py evidence.py passive.py trace_codec.py compat.py profiles.json
inside/reader.py inside/diagnosis.py inside/service.py inside/index.html inside/mark.svg
inside/screen.css inside/ui.js inside/checks.js inside/modeltrace-bank.json inside/modeltrace-core.mjs
licenses/is-gpt-nerfed.txt licenses/codex-monitor.txt licenses/codex-routing-detector.txt licenses/modeltrace.txt'''.split():
    path = root/'runtime'/name
    if path.resolve() != path or not path.is_file():
        raise ValueError(name)
    (dest/name).parent.mkdir(exist_ok=True)
    shutil.copyfile(path, dest/name)
shutil.copyfile(root/'windows/panel.py', dest/'panel.py')
