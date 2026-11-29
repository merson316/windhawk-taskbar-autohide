"""Windhawk keeps one symbol-cache entry per mod and PDB, holding the symbol
list of the last HookSymbols call on that module. A second call on taskbar.dll
overwrites the first call's entry, so every Explorer start misses the cache and
parses Taskbar.pdb again (issue #17). The mod must resolve everything it needs
from taskbar.dll in a single call.

The textual checks below need nothing but the source. The others compile the
whole mod against a stub engine (tests/whole_mod.py) and run its hook set-up
on a real taskbar.dll that kKnownBuilds has a row for, counting the
HookSymbols calls, on the symbols path and on the table's."""
import os
import re

import pytest

from matcher import FIELDS
from matcher.apply import known_builds
from whole_mod import SRC, build, symbol_key


def code_only(src):
    src = re.sub(r'(?s)/\*.*?\*/', '', src)
    return re.sub(r'//[^\n]*', '', src)


def test_taskbar_symbols_are_resolved_in_one_call():
    calls = re.findall(r'\bHookSymbols\s*\(', code_only(open(SRC).read()))
    assert len(calls) == 1, f'{len(calls)} HookSymbols calls; each one overwrites the cache entry of the one before'


def test_symbols_are_resolved_from_one_place():
    # One HookSymbols call is not enough if the function making it is called
    # from two places: the second call still replaces the first one's entry.
    code = code_only(open(SRC).read())
    uses = re.findall(r'\bResolveFromSymbols\s*\(', code)
    definitions = re.findall(r'\bbool\s+ResolveFromSymbols\s*\(', code)
    assert len(definitions) == 1
    assert len(uses) - len(definitions) == 1, \
        f'{len(uses) - len(definitions)} ResolveFromSymbols calls; expected one'


MAIN = r'''
char* Narrow(PCWSTR text) {
    static char out[1024];
    WideCharToMultiByte(CP_UTF8, 0, text, -1, out, sizeof(out), nullptr, nullptr);
    return out;
}

void PrintOriginal(const char* name, void* p) {
    printf("original %s 0x%lX\n", name,
           p ? (unsigned long)((BYTE*)p - (BYTE*)g_stubTaskbar) : 0ul);
}

// argv: dll, "symbols" or "nosymbols", then name=rva[/nosym][/nohook]...
int main(int argc, char** argv) {
    g_stubTaskbar = LoadLibraryExA(argv[1], nullptr, DONT_RESOLVE_DLL_REFERENCES);
    if (!g_stubTaskbar) return 2;
    g_stubSymbolsFail = !strcmp(argv[2], "nosymbols");
    for (int i = 3; i < argc; i++) StubParse(argv[i]);

    PCWSTR reason = HookTaskbar(g_stubTaskbar);
    printf("result %s\n", reason ? Narrow(reason) : "ready");
    printf("hooksymbols %d on taskbar.dll, %d elsewhere\n", g_stubHookSymbolsCalls,
           g_stubHookSymbolsElsewhere);
    printf("symbols %zu, %d with a hook\n", g_stubSymbolCount, g_stubSymbolHooks);
    for (int i = 0; i < g_stubHookedCount; i++) {
        const StubFunction* f = StubAt(g_stubHooked[i]);
        printf("hooked %s\n", f ? f->key : "elsewhere");
    }
    PrintOriginal("GetStuckPlace", (void*)TrayUI_GetStuckPlace_Original);
    PrintOriginal("GetAutoHideFlags", (void*)TrayUI_GetAutoHideFlags_Original);
    PrintOriginal("SetAutoHideFlags", (void*)TrayUI_SetAutoHideFlags_Original);
    PrintOriginal("GetDockedRect", (void*)TrayUI_GetDockedRect_Original);
    PrintOriginal("Unhide", (void*)TrayUI_Unhide_Original);
    PrintOriginal("SlideWindow", (void*)TrayUI_SlideWindow_Original);
    PrintOriginal("PermitAutoHide", (void*)CTaskListWnd_PermitAutoHide_Original);
    PrintOriginal("_Unhide", (void*)CSecondaryTray_Unhide_Original);
    return 0;
}
'''

# The functions the mod hooks, rather than only calls.
HOOKED_KEYS = ['TrayUI::GetAutoHideFlags(', 'TrayUI::Unhide(', 'TrayUI::SlideWindow(',
               'CTaskListWnd::PermitAutoHide(', 'CSecondaryTray::_Unhide(']


@pytest.fixture(scope='module')
def mod(tmp_path_factory):
    return build(tmp_path_factory.mktemp('symbol_cache'), MAIN)


@pytest.fixture(params=['9807', '9974', '10066'])
def known(request):
    """(dll, row) for a build kKnownBuilds has; skips where the DLL is not
    available."""
    dll = request.getfixturevalue(f'dll_{request.param}')
    row = next(b for b in known_builds(SRC) if b['version'] == f'10.0.26100.{request.param}')
    return dll, row


def run(mod, known, symbols=True, nosym=(), nohook=()):
    """The mod's hook set-up on the DLL, with the stub's HookSymbols answering
    from the row's addresses (or failing when not `symbols`). Returns
    (output lines, {name: rva} of the _Original pointers)."""
    dll, row = known
    args = []
    for field, mangled in FIELDS.items():
        if row[field]:
            flags = ('/nosym' if field in nosym else '') + ('/nohook' if field in nohook else '')
            args.append(f'{symbol_key(mangled)}=0x{row[field]:X}{flags}')
    p = mod(dll, 'symbols' if symbols else 'nosymbols', *args)
    assert p.returncode == 0, p.stdout + p.stderr
    out = p.stdout.splitlines()
    originals = {l.split()[1]: int(l.split()[2], 16) for l in out if l.startswith('original ')}
    return out, originals


def hooked(out):
    return sorted(l.split()[1] for l in out if l.startswith('hooked '))


def expected_hooks(row):
    return sorted(symbol_key(FIELDS[f]) for f in FIELDS
                  if row[f] and symbol_key(FIELDS[f]) in HOOKED_KEYS)


def test_symbols_path_makes_one_call(mod, known):
    out, originals = run(mod, known)
    _, row = known
    assert 'result ready' in out
    assert 'hooksymbols 1 on taskbar.dll, 0 elsewhere' in out
    # Every target in that one call, each only resolved, none hooked by it.
    assert f'symbols {len(FIELDS)}, 0 with a hook' in out
    assert not any('built-in' in l for l in out if l.startswith('log ') and 'not found' not in l)
    assert hooked(out) == expected_hooks(row)
    assert originals['GetStuckPlace'] == row['getStuckPlace']
    assert originals['SetAutoHideFlags'] == row['setAutoHideFlags']
    assert originals['GetDockedRect'] == row['getDockedRect']
    assert originals['_Unhide'] == row['secondaryTrayUnhide']
    if not row['secondaryTrayUnhide']:
        assert any('CSecondaryTray::_Unhide not found (symbols)' in l for l in out)


def test_table_path_makes_one_call(mod, known):
    out, originals = run(mod, known, symbols=False)
    _, row = known
    assert 'result ready' in out
    assert 'hooksymbols 1 on taskbar.dll, 0 elsewhere' in out
    assert any(f'no symbols, using the built-in addresses for taskbar.dll {row["version"]}' in l for l in out)
    assert hooked(out) == expected_hooks(row)
    assert originals['GetStuckPlace'] == row['getStuckPlace']
    assert originals['_Unhide'] == row['secondaryTrayUnhide']
    if not row['secondaryTrayUnhide']:
        assert any(f'CSecondaryTray::_Unhide not found (built-in {row["version"]})' in l for l in out)


def test_symbols_without_a_required_function_fall_back_to_the_table(mod, known):
    out, originals = run(mod, known, nosym=['slideWindow'])
    _, row = known
    assert 'result ready' in out
    assert 'hooksymbols 1 on taskbar.dll, 0 elsewhere' in out
    assert any(f'symbols lack SlideWindow, using the built-in addresses for taskbar.dll {row["version"]}' in l
               for l in out)
    assert originals['SlideWindow'] == row['slideWindow']


def test_an_optional_hook_that_fails_is_left_out(mod, known):
    out, originals = run(mod, known, nohook=['permitAutoHide'])
    assert 'result ready' in out
    assert originals['PermitAutoHide'] == 0
    assert 'CTaskListWnd::PermitAutoHide(' not in hooked(out)
    assert any('CTaskListWnd::PermitAutoHide could not be hooked (symbols): on the bottom edge' in l for l in out)


def test_an_optional_function_without_symbols_is_left_out(mod, known):
    out, originals = run(mod, known, nosym=['permitAutoHide'])
    assert 'result ready' in out
    assert originals['PermitAutoHide'] == 0
    assert any('CTaskListWnd::PermitAutoHide not found (symbols)' in l for l in out)


def test_a_required_hook_that_fails_stops_the_mod(mod, known):
    out, _ = run(mod, known, nohook=['unhide'])
    assert "result The mod could not hook the taskbar's functions." in out
    assert 'hooksymbols 1 on taskbar.dll, 0 elsewhere' in out
