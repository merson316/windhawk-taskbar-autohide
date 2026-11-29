"""Decides whether a watcher-made build PR is safe to release automatically:
every commit is signed by this PC's key, the mod gains exactly one
kKnownBuilds entry and no other, the version is the next minor, and the
README gains exactly one build row.

Usage: check_build_pr.py BASE HEAD    (run in the repo; prints each problem,
exit 1 if any)."""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from matcher import format_row  # noqa: E402
from matcher.apply import README, SRC, apply_entry, mod_version, next_minor, parse_known_builds  # noqa: E402

_NOCOLOR = ['--no-color', '--no-ext-diff']


def _git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout


def _show(repo, rev, path):
    return _git(repo, 'show', f'{rev}:{path}')


def _pubkey_file(signing_key, tmp):
    """Path to a file holding the public key: the .pub itself, or one derived
    from a private key (CI)."""
    path = os.path.expanduser(signing_key)
    if path.endswith('.pub'):
        open(path).close()
        return path
    out = subprocess.run(['ssh-keygen', '-y', '-P', '', '-f', path], check=True, capture_output=True,
                         text=True, stdin=subprocess.DEVNULL).stdout
    derived = os.path.join(tmp, 'signing.pub')
    with open(derived, 'w') as f:
        f.write(out)
    return derived


def _signature_problems(repo, base, head, signing_key):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            pubfile = _pubkey_file(signing_key, tmp)
            pub = ' '.join(open(pubfile).read().split()[:2])
            fp = next(t for t in subprocess.run(['ssh-keygen', '-lf', pubfile], check=True, capture_output=True,
                                                text=True, stdin=subprocess.DEVNULL).stdout.split()
                      if t.startswith('SHA256:'))
        except (OSError, subprocess.CalledProcessError, StopIteration) as e:
            return [f'cannot read the signing key {signing_key}: {e}']
        allowed = os.path.join(tmp, 'allowed')
        with open(allowed, 'w') as f:
            f.write(f'* namespaces="git" {pub}\n')
        out = _git(repo, '-c', f'gpg.ssh.allowedSignersFile={allowed}',
                   '-c', 'gpg.openpgp.program=/bin/false', '-c', 'gpg.x509.program=/bin/false',
                   'log', '--no-show-signature', '--format=%H %G? %GK', f'{base}..{head}')
    bad = []
    for line in out.splitlines():
        h, g, *k = line.split()
        if g != 'G' or k != [fp]:
            bad.append(f'commit {h[:12]} is not signed by this PC')
    return bad


def _readme_changes(repo, base, head):
    """(added lines, removed lines) of README.md, without the diff headers."""
    added, removed, in_hunk = [], [], False
    for l in _git(repo, 'diff', *_NOCOLOR, '--no-textconv', '--unified=0', base, head, '--', README).splitlines():
        if l.startswith('@@'):
            in_hunk = True
        elif in_hunk and l.startswith('+'):
            added.append(l[1:])
        elif in_hunk and l.startswith('-'):
            removed.append(l[1:])
    return added, removed


def _canonical_entry(b):
    """The entry as matcher.match.format_entry writes it (both use
    format_row), rebuilt from parsed fields only, so nothing else on the
    entry's lines is ever trusted."""
    k = b['pdb_key']
    guid = (int(k[:8], 16), int(k[8:12], 16), int(k[12:16], 16), bytes.fromhex(k[16:32]))
    return format_row(b['version'], guid, int(k[32:], 16), b)


def _beyond_entry(repo, base, head, entry_dict, ref, src_base, src_head):
    """True if head differs from base + exactly this entry as apply_entry
    writes it. src_base and src_head are the mod's source at each."""
    with tempfile.TemporaryDirectory() as tmp:
        src, readme = os.path.join(tmp, 'mod.wh.cpp'), os.path.join(tmp, 'README.md')
        for path, text in ((src, src_base), (readme, _show(repo, base, README))):
            with open(path, 'w') as f:
                f.write(text)
        apply_entry(src, readme, _canonical_entry(entry_dict), entry_dict['version'], ref)
        return (open(src).read() != src_head
                or open(readme).read() != _show(repo, head, README))


def problems(repo, base, head, signing_key):
    out = _signature_problems(repo, base, head, signing_key)

    names = [n for n in _git(repo, 'diff', *_NOCOLOR, '--name-only', base, head).splitlines()
             if n not in (SRC, README)]
    if names:
        out.append(f'changes files other than src/ and README.md: {", ".join(names)}')

    try:
        src_base = _show(repo, base, SRC)
        old = parse_known_builds(src_base)
        src_head = _show(repo, head, SRC)
        new = parse_known_builds(src_head)
    except (subprocess.CalledProcessError, ValueError) as e:
        return out + [f'cannot read kKnownBuilds: {e}']
    old_by = {b['version']: b for b in old}
    new_by = {b['version']: b for b in new}
    for v, b in old_by.items():
        if v not in new_by:
            out.append(f'removes existing build {v}')
        elif new_by[v] != b:
            out.append(f'changes existing build {v}')
    added = [b for b in new if b['version'] not in old_by]
    dupes = [b['version'] for b in new if b['version'] in old_by and
             sum(1 for x in new if x['version'] == b['version']) > 1]
    if dupes:
        out.append(f'adds a duplicate of build {dupes[0]}')
    elif len(new) - len(old) != len(added) or len(added) != 1:
        out.append(f'adds {len(new) - len(old)} builds, expected 1')

    v_old, v_new = mod_version(src_base), mod_version(src_head)
    try:
        want = next_minor(v_old)
    except (AttributeError, ValueError):
        want = None
    if not v_new or not want or v_new != want:
        out.append(f'version {v_new} is not the next minor {want} after {v_old}')

    plus, minus = _readme_changes(repo, base, head)
    if len(added) == 1:
        ok = len(plus) == 1 and not minus and plus[0].startswith(f'| {added[0]["version"]} |')
    else:
        ok = len(plus) == 1 and not minus
    if not ok:
        out.append('README.md must add exactly one build row')

    # Check 5: head is exactly base plus this one entry, byte for byte.
    if not dupes and len(added) == 1 and not names:
        row = re.fullmatch(r'\| (10\.0\.\d+\.\d+) \| (10\.0\.\d+\.\d+) \|', plus[0]) if len(plus) == 1 else None
        try:
            if not row or row[1] != added[0]['version']:
                raise ValueError('no reference version')
            if _beyond_entry(repo, base, head, added[0], row[2], src_base, src_head):
                out.append(BEYOND)
        except (ValueError, StopIteration, subprocess.CalledProcessError):
            out.append(BEYOND)
    return out


BEYOND = 'src/ or README.md has changes beyond the new build entry'


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    key = subprocess.run(['git', 'config', 'user.signingkey'], capture_output=True, text=True).stdout.strip()
    found = problems(os.getcwd(), argv[1], argv[2], key)
    for p in found:
        print(p)
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
