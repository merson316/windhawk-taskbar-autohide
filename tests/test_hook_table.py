"""The mod lists the taskbar functions it hooks or calls once, in its Target
enum and the kTargets table, and a kKnownBuilds row gives their addresses in
that order. tools/matcher writes those rows in the order of its FIELDS, so the
two orders must agree. Then the table's check on built-in addresses,
KnownBuildLooksRight, compiled with the whole mod and run against a real
taskbar.dll: a row's addresses pass, and moving any one of them off its
function start makes the whole row fail."""
import re

import pytest

from matcher import FIELDS, OPTIONAL
from whole_mod import SRC, build, symbol_key


def source():
    return open(SRC).read()


def test_target_enum_is_in_field_order():
    body = re.search(r'(?s)\benum Target \{(.*?)\};', source())[1]
    names = re.findall(r'\bk(\w+)', body)
    assert names[-1] == 'TargetCount'
    assert [n[0].lower() + n[1:] for n in names[:-1]] == list(FIELDS)


def test_target_table_is_in_field_order():
    # Each entry's first symbol names the function, as its public symbol does.
    body = re.search(r'(?s)^const HookTarget kTargets\[kTargetCount\] = \{(.*?)^\};', source(), re.M)[1]
    entries = re.findall(r'(?m)^    (?:Called|Hooked)\(L"[^"]*",\s*LR"\((.*?)\)"', body)
    assert len(entries) == len(FIELDS)
    for symbol, (field, mangled) in zip(entries, FIELDS.items()):
        assert symbol_key(mangled) in symbol, f'{field}: {symbol}'


def test_rows_give_addresses_without_braces():
    # tools/matcher/apply.py reads and writes rows as a flat list after the
    # age; KnownBuild's array takes them by brace elision.
    assert re.search(r'(?m)^    DWORD rva\[kTargetCount\];', source())


MAIN = r'''
int main(int argc, char** argv) {
    HMODULE m = LoadLibraryExA(argv[1], nullptr, DONT_RESOLVE_DLL_REFERENCES);
    if (!m) return 2;
    for (int i = 0; i < kTargetCount; i++) {
        printf("target %d optional %d hook %d leaf %d\n", i, kTargets[i].optional ? 1 : 0,
               kTargets[i].hook ? 1 : 0, kTargets[i].leafBody ? 1 : 0);
    }
    // The row for the version named in argv[2].
    const KnownBuild* b = nullptr;
    for (const KnownBuild& k : kKnownBuilds) {
        char version[64];
        WideCharToMultiByte(CP_ACP, 0, k.version, -1, version, sizeof(version), nullptr, nullptr);
        if (!lstrcmpA(argv[2], version)) b = &k;
    }
    if (!b) return 3;
    printf("table %d\n", KnownBuildLooksRight(m, *b));
    for (int i = 0; i < kTargetCount; i++) {
        KnownBuild moved = *b;
        if (!moved.rva[i]) continue;
        moved.rva[i] += 0x10;
        printf("moved %d %d\n", i, KnownBuildLooksRight(m, moved));
    }
    KnownBuild outside = *b;
    outside.rva[kGetStuckPlace] = 0x7FFFFFF0;
    printf("outside %d\n", KnownBuildLooksRight(m, outside));
    for (int i = 0; i < kTargetCount; i++) {
        KnownBuild without = *b;
        without.rva[i] = 0;
        printf("without %d %d\n", i, KnownBuildLooksRight(m, without));
    }
    return 0;
}
'''


@pytest.fixture(scope='module')
def mod(tmp_path_factory):
    return build(tmp_path_factory.mktemp('hook_table'), MAIN)


@pytest.fixture(params=['9807', '9974', '10066'])
def known(request):
    return request.getfixturevalue(f'dll_{request.param}'), f'10.0.26100.{request.param}'


def lines(out, word):
    return [l.split()[1:] for l in out if l.split()[0] == word]


def test_known_build_check(mod, known):
    dll, version = known
    p = mod(dll, version)
    assert p.returncode == 0, p.stdout + p.stderr
    out = p.stdout.splitlines()
    targets = {int(t[0]): dict(zip(t[1::2], map(int, t[2::2]))) for t in lines(out, 'target')}
    optional = {i for i, t in targets.items() if t['optional']}
    fields = list(FIELDS)

    # Whatever the matcher may record as absent the mod must work without.
    assert {fields.index(f) for f in OPTIONAL} <= optional
    # Only GetStuckPlace, a leaf with no unwind entry, is checked by its body.
    assert [i for i, t in targets.items() if t['leaf']] == [fields.index('getStuckPlace')]

    assert 'table 1' in out
    # Every address moved off its function start fails the row, optional ones
    # included.
    assert all(ok == '0' for _, ok in lines(out, 'moved'))
    assert lines(out, 'outside') == [['0']]
    # A row without an address passes only where the function is optional.
    for i, ok in lines(out, 'without'):
        assert ok == ('1' if int(i) in optional else '0'), f'{fields[int(i)]} left out'
