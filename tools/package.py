"""Build a portable, ad-hoc signed Apple Silicon installer from pinned inputs."""
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manage as m

CACHE = m.ROOT/'build/portable'
NAME = 'CodexModelMonitor'
PYTHON = ('https://github.com/astral-sh/python-build-standalone/releases/download/20261215/'
          'cpython-3.13.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz',
          'd48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8')
NOTICES = ('https://codeload.github.com/astral-sh/python-build-standalone/tar.gz/refs/tags/20261215',
           '05b0f102c23732e11ebeab2a65e5e16c378cd786eaf59c4337772ec15f023fb0')


def run(*args):
    subprocess.run(args, check=True, cwd=m.ROOT)


def archive(name, spec):
    file = CACHE/name
    if not file.exists():
        run('/usr/bin/curl', '-qfsSL', '--retry', '2', spec[0], '-o', file)
    if hashlib.sha256(file.read_bytes()).hexdigest() != spec[1]:
        raise RuntimeError('Checksum mismatch: ' + name)
    return tarfile.open(file)


def runtime(dest):
    with archive('python.tgz', PYTHON) as src:
        for item in src:
            if not item.isfile():
                continue
            name = item.name
            if name == 'python/bin/python3.13':
                name = 'python/bin/python3'
            elif name != 'python/lib/libpython3.13.dylib':
                if not name.startswith('python/lib/python3.13/') or any(x in name for x in (
                        '/site-packages/', '/__pycache__/', '/ensurepip/', '/config-3.', '/_tkinter.')):
                    continue
            path = dest/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(src.extractfile(item).read())
            path.chmod(0o700 if item.mode & 0o111 else 0o600)
    licenses = dest/'licenses/standalone'
    licenses.mkdir()
    with archive('licenses.tgz', NOTICES) as src:
        for item in src:
            if item.isfile() and item.name.split('/', 1)[-1].startswith(('LICENSE','python-licenses')):
                (licenses/Path(item.name).name).write_bytes(src.extractfile(item).read())


def sanitize(info):
    if not (info.isdir() or info.isfile()):
        raise ValueError(info.name)
    info.uid = info.gid = info.mtime = 0
    info.uname = info.gname = ''
    info.pax_headers = {}
    return info


def build(work):
    app = work/(NAME+'.app')
    contents = app/'Contents'
    exe = contents/'MacOS'/NAME
    exe.parent.mkdir(parents=True)
    resources = contents/'Resources'
    resources.mkdir()
    (contents/'Info.plist').write_bytes(plistlib.dumps(dict(
        CFBundleIdentifier='local.codexmodelmonitor.installer', CFBundlePackageType='APPL',
        CFBundleExecutable=NAME, CFBundleName='Codex Model Monitor', CFBundleVersion='2',
        CFBundleShortVersionString='0.2.0', LSMinimumSystemVersion='13.0')))
    run('/usr/bin/swiftc', '-swift-version', '5', '-O', 'tools/Installer.swift', '-o', exe)
    payload = work/'payload'
    payload.mkdir(mode=0o700)
    m.copy_sources(payload)
    m.compile_native(payload)
    (payload/'tools').mkdir()
    for file in ['manage.py', 'portable.py']:
        shutil.copyfile(m.ROOT/'tools'/file, payload/'tools'/file)
    runtime(payload)
    with tarfile.open(resources/'payload.tar.gz', 'w:gz', compresslevel=6) as tar:
        tar.add(payload, arcname='.', filter=sanitize)
    run('/usr/bin/codesign', '--force', '--sign', '-', app)
    run('/usr/bin/codesign', '--verify', '--strict', app)
    run(exe, '--self-test')
    out = CACHE/(NAME+'-macOS-arm64.zip')
    run('/usr/bin/ditto', '--norsrc', '--noextattr', '--noqtn', '-c', '-k', '--keepParent', app, out)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix('.zip.sha256').write_text(digest + '  ' + out.name + '\n')
    print(out.name, digest)


if __name__ == '__main__':
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        raise SystemExit('Build on an Apple Silicon Mac.')
    os.umask(0o077)
    os.environ['MACOSX_DEPLOYMENT_TARGET'] = '13.0'
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as d:
        build(Path(d))
