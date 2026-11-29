import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from make_debug_build import debug_source, has_switch  # noqa: E402

SRC = os.path.join(ROOT, 'src', 'taskbar-autohide-any-edge.wh.cpp')


def source():
    with open(SRC, newline='') as f:
        return f.read()


def test_debug_build_differs_by_one_line():
    a, b = source().split('\n'), debug_source(source()).split('\n')
    assert len(a) == len(b)
    changed = [(x.rstrip('\r'), y.rstrip('\r')) for x, y in zip(a, b) if x != y]
    assert changed == [('// #define TASKBAR_AUTOHIDE_DEBUG', '#define TASKBAR_AUTOHIDE_DEBUG')]


def test_shipped_source_has_the_detailed_log_off():
    assert has_switch(source())
    assert '\n#define TASKBAR_AUTOHIDE_DEBUG' not in source()


def test_line_endings_do_not_matter():
    # A checkout on Windows may have CRLF line endings.
    crlf = source().replace('\r\n', '\n').replace('\n', '\r\n')
    assert has_switch(crlf)
    out = debug_source(crlf)
    assert '\r\n#define TASKBAR_AUTOHIDE_DEBUG\r\n' in out
    assert out.count('\r\n') == crlf.count('\r\n') and len(out) == len(crlf) - 3


def test_a_source_without_the_switch_is_refused():
    with pytest.raises(ValueError):
        debug_source('int main() {}\n')
    assert not has_switch('int main() {}\n')


def test_only_the_debug_build_logs_each_request():
    # The lines a debug build adds go through DLog, which is nothing in the
    # shipped build.
    text = source()
    assert '#define DLog(...) ((void)0)' in text
    assert 'DLog(L"taskbar %p: Windows asks' in text
    assert 'Wh_Log(L"taskbar %p: Windows asks' not in text


WINDHAWK = os.environ.get('WINDHAWK_DIR', '/mnt/c/Program Files/Windhawk')


def test_debug_build_compiles(tmp_path):
    # Needs Windhawk's compiler, as tests/windhawk_compiler.py does: skipped
    # where it is not installed, required where CI names it.
    if os.name == 'nt':
        # On Windows itself the script needs Git's bash, which Python does not
        # find by name. CI compiles the debug build there in a step of its own.
        pytest.skip('compiled by a CI step on Windows')
    if not os.path.exists(os.path.join(WINDHAWK, 'Compiler/bin/clang++.exe')):
        if 'WINDHAWK_DIR' in os.environ:
            pytest.fail(f"Windhawk's compiler is not at {WINDHAWK}")
        pytest.skip("Windhawk's compiler is not installed")
    out = tmp_path / 'debug.wh.cpp'
    out.write_text(debug_source(source()), newline='')
    r = subprocess.run([os.path.join(ROOT, 'tools', 'compile-mod.sh'), str(out), str(tmp_path / 'debug.dll')],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
