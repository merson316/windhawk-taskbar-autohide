"""Reads and extends the mod's kKnownBuilds table and the README's list of
builds it covers."""
import re

from . import FIELDS, HOOKED, OPTIONAL

# Repo-relative paths of the mod's source and the README.
SRC = 'src/taskbar-autohide-any-edge.wh.cpp'
README = 'README.md'

_ENTRY = re.compile(
    r'\{L"(?P<version>[\d.]+)",\s*'
    r'\{0x(?P<d1>[0-9A-Fa-f]{1,8}),\s*0x(?P<d2>[0-9A-Fa-f]{1,4}),\s*0x(?P<d3>[0-9A-Fa-f]{1,4}),\s*'
    r'\{(?P<d4>(?:0x[0-9A-Fa-f]{1,2},\s*){7}0x[0-9A-Fa-f]{1,2})\}\},\s*(?P<age>\d+),\s*'
    r'(?P<rvas>(?:0x[0-9A-Fa-f]+,\s*){%d,%d}0x[0-9A-Fa-f]+)\}' % (len(HOOKED) - 1, len(FIELDS) - 1))
_TABLE = re.compile(r'(const KnownBuild kKnownBuilds\[\] = \{\n)(?P<body>.*?)(^\};)', re.S | re.M)
_VERSION = re.compile(r'^(// @version\s+)(\d+\.\d+\.\d+)$', re.M)
_MOD_VERSION = re.compile(r'(?m)^// @version\s+(\S+)$')
_README_ROW = re.compile(r'^\| (10\.0\.\d+\.\d+) \| (10\.0\.\d+\.\d+) \|$', re.M)


def _table(text):
    m = _TABLE.search(text)
    if not m:
        raise ValueError('kKnownBuilds not found')
    return m


def mod_version(text):
    """The source's // @version, or None if it has none."""
    m = _MOD_VERSION.search(text)
    return m[1] if m else None


def next_minor(version):
    """The version a build release bumps to: the next minor, patch 0."""
    major, minor, _ = version.split('.')
    return f'{major}.{int(minor) + 1}.0'


def known_builds(src_path):
    """parse_known_builds of the source file at src_path."""
    return parse_known_builds(open(src_path).read())


def parse_known_builds(text):
    """The table's entries. A row may stop after the required addresses, as
    every row did before the optional column existed: C++ zero-fills the rest
    of the struct, so an optional address left out reads as 0, absent."""
    out = []
    for m in _ENTRY.finditer(_table(text).group('body')):
        d4 = ''.join(f'{int(b, 16):02X}' for b in re.findall(r'0x([0-9A-Fa-f]+)', m['d4']))
        rvas = [int(v, 16) for v in re.findall(r'0x([0-9A-Fa-f]+)', m['rvas'])]
        entry = {'version': m['version'],
                 'pdb_key': f'{int(m["d1"], 16):08X}{int(m["d2"], 16):04X}{int(m["d3"], 16):04X}{d4}{int(m["age"]):X}'}
        entry.update(dict.fromkeys(OPTIONAL, 0))
        entry.update(zip(FIELDS, rvas))
        out.append(entry)
    return out


def apply_entry(src_path, readme_path, entry_line, version, base_version):
    """Add entry_line to kKnownBuilds and the README, bump the mod's minor
    version, and return the new version."""
    text = open(src_path).read()
    new = _ENTRY.search(entry_line)
    if not new:
        raise ValueError('entry_line is not a KnownBuild initializer')
    new_guid = tuple(new.group('d1', 'd2', 'd3', 'd4', 'age'))
    for m in _ENTRY.finditer(_table(text).group('body')):
        if tuple(m.group('d1', 'd2', 'd3', 'd4', 'age')) == new_guid:
            raise ValueError(f'{version}: already in kKnownBuilds as {m["version"]}')

    t = _table(text)
    body = t.group('body') + \
        f'    // Matched against {base_version} by tools/match-build.py.\n' + entry_line.rstrip('\n') + '\n'
    text = text[:t.start('body')] + body + text[t.end('body'):]

    v = _VERSION.search(text)
    bumped = next_minor(v[2])
    text = text[:v.start()] + f'{v[1]}{bumped}' + text[v.end():]
    with open(src_path, 'w') as f:
        f.write(text)

    readme = open(readme_path).read()
    rows = list(_README_ROW.finditer(readme))
    if not rows:
        raise ValueError('README build table not found')
    end = rows[-1].end()
    readme = readme[:end] + f'\n| {version} | {base_version} |' + readme[end:]
    with open(readme_path, 'w') as f:
        f.write(readme)
    return bumped
