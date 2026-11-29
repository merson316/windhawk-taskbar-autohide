"""Fixtures for real taskbar.dll builds and their PDBs. Each comes from this
PC's WinSxS or Windhawk's symbol cache when present, else from Microsoft's
symbol server into ~/.cache/taskbar-matcher. Without either the test skips,
unless TASKBAR_FIXTURES=required (as in CI), where a missing file fails."""
import glob
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))

from matcher import reference  # noqa: E402
from matcher.apply import SRC, apply_entry, mod_version, next_minor  # noqa: E402
from matcher.reference import fetch_dll, fetch_pdb  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

FAKE = ('    {L"10.0.26100.9999",\n'
        '     {0x11111111, 0x1111, 0x1111, {0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x11}},\n'
        '     1, 0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7},\n')

WINSXS = os.environ.get('WINSXS', '/mnt/c/Windows/WinSxS')

# version: (TimeDateStamp, SizeOfImage) -- the symbol server's key for the DLL.
DLLS = {9278: (0x32859388, 0x304000), 9549: (0xE8E4B3D1, 0x308000), 9807: (0x7BA9A532, 0x31A000),
        9974: (0xC018D413, 0x31A000), 10066: (0x68CEA99D, 0x320000)}
PDBS = {9278: 'EB0D05FD4C8B8C721BFCBF0624FCD2881', 9549: '0A5DD95BEF53208B28B2F3D8586E64261',
        9807: '1AF71656D4C04FBD463BFF7E4ED169CE1', 9974: '63C1425A7856E31E2D8C1BCEE438EF9E1'}


def _missing(what):
    if os.environ.get('TASKBAR_FIXTURES') == 'required':
        pytest.fail(f'fixture unavailable: {what}')
    pytest.skip(f'not available: {what}')


# The real locations, captured before any test stubs them: a fixture resolved
# after a stub must still fetch the real file.
_REAL = {k: getattr(reference, k) for k in ('MSDL', 'SYMBOLS', 'CACHE')}


def _fetch(fetch, *key):
    stubbed = {k: getattr(reference, k) for k in _REAL}
    try:
        for k, v in _REAL.items():
            setattr(reference, k, v)
        return fetch(*key)
    except (urllib.error.URLError, OSError, ValueError) as e:
        _missing(f'{key}: {e}')
    finally:
        for k, v in stubbed.items():
            setattr(reference, k, v)


def _dll(ver):
    hits = glob.glob(f'{WINSXS}/amd64_microsoft-windows-taskbar-dll_31bf3856ad364e35_10.0.26100.{ver}_none_*/Taskbar.dll')
    return hits[0] if hits else _fetch(fetch_dll, *DLLS[ver]) or _missing(f'taskbar.dll {ver}')


def _pdb(ver):
    return _fetch(fetch_pdb, PDBS[ver]) or _missing(f'Taskbar.pdb {ver}')


@pytest.fixture
def dll_9278():
    return _dll(9278)


@pytest.fixture
def dll_9549():
    return _dll(9549)


@pytest.fixture
def dll_9807():
    return _dll(9807)


@pytest.fixture
def pdb_9278():
    return _pdb(9278)


@pytest.fixture
def pdb_9549():
    return _pdb(9549)


@pytest.fixture
def pdb_9807():
    return _pdb(9807)


@pytest.fixture
def dll_9974():
    return _dll(9974)


@pytest.fixture
def pdb_9974():
    return _pdb(9974)


@pytest.fixture
def dll_10066():
    # Microsoft reworked SlideWindow and SetAutoHideFlags in this build. Its
    # DLL was not on the symbol server when these tests were written, so a
    # machine without it in WinSxS skips, even where fixtures are required.
    try:
        return _dll(10066)
    except pytest.fail.Exception as e:
        pytest.skip(str(e))


# -- git repos and the watcher's world ----------------------------------------

def git(cwd, *args, signed=True):
    pre = [] if signed else ['-c', 'commit.gpgsign=false']
    return subprocess.run(['git', '-C', str(cwd), *pre, *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def bare_origin(origin):
    """A bare clone of this repo at `origin` whose main is what is checked out
    here, so clones test the code being edited."""
    subprocess.run(['git', 'clone', '-q', '--bare', REPO, str(origin)], check=True)
    # Clones check out main even when this repo is on a feature branch.
    git(origin, 'symbolic-ref', 'HEAD', 'refs/heads/main')
    # ...and test what is checked out here, not whatever main happens to be.
    git(origin, 'update-ref', 'refs/heads/main', git(REPO, 'rev-parse', 'HEAD'))
    return origin


def drop_9807(src_text):
    """The mod's source without its 9807 entry, as if that build were new."""
    return re.sub(r'    // Matched against 10\.0\.26100\.9549.*?0x35C40\},\n', '', src_text, flags=re.S)


def stage(tmp_path, dll, ver):
    """Put a taskbar.dll in the test WinSxS, as Windows does before the restart."""
    d = tmp_path / f'WinSxS/amd64_microsoft-windows-taskbar-dll_31bf3856ad364e35_10.0.26100.{ver}_none_0'
    d.mkdir(parents=True)
    os.symlink(dll, d / 'Taskbar.dll')


@pytest.fixture
def msdl(request):
    """A symbol server that has nothing (404, or the status given as param):
    keeps the tools off the network."""
    status = getattr(request, 'param', 404)

    class H(http.server.BaseHTTPRequestHandler):
        def _reply(self):
            self.send_response(status)
            self.end_headers()
        do_HEAD = do_GET = _reply

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{srv.server_port}'
    srv.shutdown()


OLD = '2026-01-01T00:00:00Z'


class World:
    def __init__(self, tmp):
        self.tmp = tmp
        self.origin = tmp / 'origin.git'
        self.author = tmp / 'author'
        self.checkout = tmp / 'repo'
        self.state = tmp / 'gh.json'
        self.gh_log = tmp / 'gh.log'
        self.notes = tmp / 'notify.log'
        self.bin = tmp / 'bin'

    def gh(self, **changes):
        state = json.loads(self.state.read_text()) if self.state.exists() else {'prs': []}
        state.update(changes)
        self.state.write_text(json.dumps(state))
        return state

    def pr(self, number, build='10.0.26100.9999', created=OLD, draft=False, cross=False, signed=True):
        """A PR shaped like the watcher's for `build`, published as #number."""
        branch = f'build/{build}'
        git(self.author, 'fetch', '-q', 'origin')
        git(self.author, 'switch', '-q', '-C', branch, 'origin/main')
        entry = FAKE.replace('10.0.26100.9999', build)
        apply_entry(str(self.author / SRC), str(self.author / 'README.md'), entry, build, '10.0.26100.9807')
        git(self.author, 'add', SRC, 'README.md')
        pre = [] if signed else ['-c', 'commit.gpgsign=false']
        git(self.author, *pre, 'commit', '-q', '-m', f'feat: built-in addresses for taskbar.dll {build}\n\n'
            'Matched against 10.0.26100.9807 by tools/match-build.py.\n')
        sha = git(self.author, 'rev-parse', 'HEAD')
        git(self.author, 'push', '-q', '-f', 'origin', f'HEAD:refs/heads/{branch}', f'HEAD:refs/pull/{number}/head')
        state = self.gh()
        state['prs'].append({'number': number, 'headRefName': branch, 'headRefOid': sha, 'createdAt': created,
                             'isDraft': draft, 'isCrossRepository': cross, 'baseRefName': 'main', 'body': ''})
        self.gh(prs=state['prs'])
        return sha

    def next_version(self):
        return next_minor(mod_version(git(self.origin, 'show', f'main:{SRC}')))

    def log(self):
        return self.gh_log.read_text() if self.gh_log.exists() else ''

    def notified(self):
        return self.notes.read_text() if self.notes.exists() else ''

    def env(self, msdl_base):
        return {'PATH': f'{self.bin}:{os.environ["PATH"]}', 'GH_STATE': str(self.state), 'GH_LOG': str(self.gh_log),
                'GH_ORIGIN': str(self.origin), 'MSDL_BASE': msdl_base, 'CI_EVERY': '0.05', 'CI_WAIT': '2',
                'NOTIFY_CMD': f'sh -c \'echo "$*" >> {self.notes}\' notify',
                # Installing stops at the layout check: no Windhawk here.
                'WINDHAWK_DIR': str(self.tmp / 'no-windhawk'), 'WINDHAWK_DATA': str(self.tmp / 'no-windhawk-data'),
                'INSTALL_STAGING': str(self.tmp / 'staging'), 'REG_CMD': 'false', 'SCHTASKS_CMD': 'false'}


@pytest.fixture
def world(tmp_path):
    """origin/main holds the tools being edited here (a clone made to release
    must run them) but not 9807, and a check-builds.py that stays off the
    network. The owner's checkout is a clone of it."""
    w = World(tmp_path)
    bare_origin(w.origin)
    subprocess.run(['git', 'clone', '-q', str(w.origin), str(w.author)], check=True)
    src = w.author / SRC
    src.write_text(drop_9807(src.read_text()))
    for d in ('tools', '.github'):
        shutil.copytree(os.path.join(REPO, d), w.author / d, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__'))
    (w.author / 'tools/check-builds.py').write_text('')
    git(w.author, 'add', '-A', 'src', 'tools', '.github')
    git(w.author, 'commit', '-q', '-m', 'test: drop 9807, tools under test')
    git(w.author, 'push', '-q', 'origin', 'HEAD:main')
    subprocess.run(['git', 'clone', '-q', str(w.origin), str(w.checkout)], check=True)
    os.symlink(os.path.join(REPO, '.venv'), w.checkout / '.venv')
    (w.checkout / '.git/info/exclude').write_text('.venv\n')
    w.bin.mkdir()
    shutil.copy(os.path.join(REPO, 'tests/fake_gh.py'), w.bin / 'gh')
    (w.bin / 'gh').chmod(0o755)
    w.gh()
    return w


@pytest.fixture
def ar(world, msdl, monkeypatch):
    """autorelease, run in-process from the owner's checkout."""
    for k, v in world.env(msdl).items():
        monkeypatch.setenv(k, v)
    monkeypatch.chdir(world.checkout)
    import autorelease
    import watch_build
    monkeypatch.setattr(watch_build, 'REPO', str(world.checkout))
    (world.tmp / 't').mkdir()
    monkeypatch.setattr(tempfile, 'tempdir', str(world.tmp / 't'))
    monkeypatch.setattr(reference, 'CACHE', str(world.tmp / 'cache'))
    return autorelease
