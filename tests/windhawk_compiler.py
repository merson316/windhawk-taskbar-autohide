"""Windhawk's compiler, for tests that compile part of the mod
(test_mod_logic.py). Tests that compile the whole mod use whole_mod.py."""
import os
import subprocess

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SRC = os.path.join(REPO, 'src/taskbar-autohide-any-edge.wh.cpp')
WINDHAWK = os.environ.get('WINDHAWK_DIR', '/mnt/c/Program Files/Windhawk')
CLANG = os.path.join(WINDHAWK, 'Compiler/bin/clang++.exe')


def compile_harness(tmp_path, code):
    """Compile code with Windhawk's compiler. Returns (exe path, function
    turning a path into one the exe can open)."""
    if not os.path.exists(CLANG):
        if 'WINDHAWK_DIR' in os.environ:   # named explicitly, as in CI: must be there
            pytest.fail(f'no compiler at {CLANG}')
        pytest.skip("Windhawk's compiler is not installed")
    (tmp_path / 'harness.cpp').write_text(code)
    exe = tmp_path / 'harness.exe'
    if os.name == 'nt':   # CI runs this on Windows itself
        win = str
    else:
        win = lambda p: subprocess.run(['wslpath', '-w', str(p)], capture_output=True, text=True).stdout.strip()
    p = subprocess.run([CLANG, '-std=c++23', '-O2', '-target', 'x86_64-w64-mingw32',
                        win(tmp_path / 'harness.cpp'), '-o', win(exe)],
                       capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(CLANG)))
    assert p.returncode == 0, p.stderr
    exe.chmod(0o755)   # written from Windows, so it lands without the execute bit
    return exe, win

