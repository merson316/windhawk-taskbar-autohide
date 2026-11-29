"""The debug build of the mod: the same source with its detailed log switched
on. One line differs, and nothing else.

    tools/make_debug_build.py [mod.wh.cpp] [out.wh.cpp]     (default: the shipped mod, to stdout)
"""
import os
import re
import sys

from matcher.apply import SRC as _SRC

# The switch, on a line of its own, whatever the line ending: a checkout on
# Windows may have CRLF.
OFF = re.compile(r'(?m)^// #define TASKBAR_AUTOHIDE_DEBUG(?=\r?$)')
ON = '#define TASKBAR_AUTOHIDE_DEBUG'
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', _SRC)


def has_switch(source):
    return len(OFF.findall(source)) == 1


def debug_source(source):
    """source with the detailed log on. Raises ValueError when the source has
    no switch for it, or more than one."""
    if not has_switch(source):
        raise ValueError("expected exactly one line '// #define TASKBAR_AUTOHIDE_DEBUG'")
    return OFF.sub(ON, source)


def main(argv):
    with open(argv[1] if len(argv) > 1 else SRC, newline='') as f:
        source = f.read()
    try:
        out = debug_source(source)
    except ValueError as e:
        sys.exit(f'no debug build: {e}')
    if len(argv) > 2:
        with open(argv[2], 'w', newline='') as f:
            f.write(out)
    else:
        sys.stdout.write(out)


if __name__ == '__main__':
    main(sys.argv)
