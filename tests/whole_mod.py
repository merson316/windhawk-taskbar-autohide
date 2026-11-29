"""The whole mod, compiled into a test program with Windhawk's own compiler and
headers and the flags Windhawk uses, with the engine replaced by a stub. The
stub stands in for windhawk.lib: it records each HookSymbols and
SetFunctionHook call, answers HookSymbols from addresses the test gives it, and
prints the mod's log to stdout. A test appends a main() of its own, which can
call anything in the mod."""
import os
import re
import subprocess

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SRC = os.path.join(REPO, 'src/taskbar-autohide-any-edge.wh.cpp')
WINDHAWK = os.environ.get('WINDHAWK_DIR', '/mnt/c/Program Files/Windhawk')
CLANG = os.path.join(WINDHAWK, 'Compiler/bin/clang++.exe')

STUB = r'''
// ------------------------------------------------------------- stub engine
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// What the test tells the stub: the address of each function by a part of its
// undecorated name ("TrayUI::GetStuckPlace("), which of them HookSymbols
// leaves out, and which SetFunctionHook refuses.
struct StubFunction {
    char key[96];
    DWORD rva;
    bool fromSymbols;
    bool hookFails;
};
StubFunction g_stubFunctions[32];
int g_stubFunctionCount = 0;
HMODULE g_stubTaskbar = nullptr;
bool g_stubSymbolsFail = false;

int g_stubHookSymbolsCalls = 0;       // on g_stubTaskbar
int g_stubHookSymbolsElsewhere = 0;   // on any other module
size_t g_stubSymbolCount = 0;         // entries in the last call
int g_stubSymbolHooks = 0;            // of them, entries with a hook function

void* g_stubHooked[32];
int g_stubHookedCount = 0;

void StubPrintW(PCWSTR text) {
    char out[4096];
    WideCharToMultiByte(CP_UTF8, 0, text, -1, out, sizeof(out), nullptr, nullptr);
    fputs(out, stdout);
}

const StubFunction* StubAt(void* address) {
    for (int i = 0; i < g_stubFunctionCount; i++) {
        if ((BYTE*)g_stubTaskbar + g_stubFunctions[i].rva == address) {
            return &g_stubFunctions[i];
        }
    }
    return nullptr;
}

// "name=0x1234", "name=0x1234/nosym" or "name=0x1234/nohook".
void StubParse(const char* arg) {
    StubFunction& f = g_stubFunctions[g_stubFunctionCount++];
    const char* eq = strchr(arg, '=');
    snprintf(f.key, sizeof(f.key), "%.*s", (int)(eq - arg), arg);
    f.rva = (DWORD)strtoul(eq + 1, nullptr, 16);
    f.fromSymbols = !strstr(eq, "/nosym");
    f.hookFails = strstr(eq, "/nohook") != nullptr;
}

extern "C" {

BOOL InternalWh_IsLogEnabled(void*) {
    return TRUE;
}

void InternalWh_Log(void*, PCWSTR format, va_list args) {
    WCHAR line[2048];
    _vsnwprintf(line, ARRAYSIZE(line) - 1, format, args);
    line[ARRAYSIZE(line) - 1] = 0;
    fputs("log ", stdout);
    StubPrintW(line);
    fputs("\n", stdout);
}

int InternalWh_GetIntSetting(void*, PCWSTR, va_list) {
    return 0;
}

BOOL InternalWh_SetFunctionHook(void*, void* target, void* hook,
                                void** original) {
    const StubFunction* f = StubAt(target);
    if (!hook || (f && f->hookFails)) {
        return FALSE;
    }
    g_stubHooked[g_stubHookedCount++] = target;
    if (original) {
        *original = target;   // a trampoline that is the function itself
    }
    return TRUE;
}

BOOL InternalWh_HookSymbols(void*, HMODULE module, const WH_SYMBOL_HOOK* hooks,
                            size_t count, const WH_HOOK_SYMBOLS_OPTIONS*) {
    if (module != g_stubTaskbar) {
        g_stubHookSymbolsElsewhere++;
        return FALSE;
    }
    g_stubHookSymbolsCalls++;
    g_stubSymbolCount = count;
    g_stubSymbolHooks = 0;
    for (size_t i = 0; i < count; i++) {
        if (hooks[i].hookFunction) {
            g_stubSymbolHooks++;
        }
    }
    if (g_stubSymbolsFail) {
        return FALSE;
    }
    for (size_t i = 0; i < count; i++) {
        char name[512];
        const auto& s = hooks[i].symbols[0];
        int n = WideCharToMultiByte(CP_UTF8, 0, s.string, (int)s.length, name,
                                    sizeof(name) - 1, nullptr, nullptr);
        name[n] = 0;
        for (int j = 0; j < g_stubFunctionCount; j++) {
            const StubFunction& f = g_stubFunctions[j];
            if (f.fromSymbols && strstr(name, f.key) && hooks[i].pOriginalFunction) {
                *hooks[i].pOriginalFunction = (BYTE*)module + f.rva;
            }
        }
    }
    return TRUE;
}

}  // extern "C"
'''


def symbol_key(mangled):
    """The part of a function's undecorated name the stub matches on, from its
    public symbol: '?GetStuckPlace@TrayUI@@UEAAIXZ' -> 'TrayUI::GetStuckPlace('."""
    m = re.match(r'\?(\w+)@(\w+)@@', mangled)
    return f'{m[2]}::{m[1]}('


def _meta(src, key):
    m = re.search(rf'(?m)^// @{key}\s+(.*?)\s*$', src)
    return m[1] if m else ''


def build(tmp_path, main):
    """Compile the mod with the stub engine and `main` after it. Returns a
    runner taking the program's arguments, the first of them a DLL path."""
    if not os.path.exists(CLANG):
        if 'WINDHAWK_DIR' in os.environ:   # named explicitly, as in CI: must be there
            pytest.fail(f'no compiler at {CLANG}')
        pytest.skip("Windhawk's compiler is not installed")
    src = open(SRC, newline='').read()
    (tmp_path / 'whole.cpp').write_text(src + STUB + main, newline='')
    exe = tmp_path / 'whole.exe'
    if os.name == 'nt':   # CI runs this on Windows itself
        win = str
    else:
        win = lambda p: subprocess.run(['wslpath', '-w', str(p)], capture_output=True, text=True).stdout.strip()
    # The flags of tools/compile-mod.sh (Windhawk's compileModInternal), less
    # those that make a DLL, and the stub in place of windhawk.lib. Linked
    # statically: the program would otherwise need Windhawk's libc++.dll, and
    # Windows stops a program that lacks a DLL with a dialog nobody answers.
    p = subprocess.run([CLANG, '-std=c++23', '-O2', '-DUNICODE', '-D_UNICODE',
                        '-DWINVER=0x0A00', '-D_WIN32_WINNT=0x0A00', '-D_WIN32_IE=0x0A00',
                        '-DNTDDI_VERSION=0x0A000008', '-D__USE_MINGW_ANSI_STDIO=0', '-DWH_MOD',
                        f'-DWH_MOD_ID=L"{_meta(src, "id")}"', f'-DWH_MOD_VERSION=L"{_meta(src, "version")}"',
                        '-x', 'c++', win(tmp_path / 'whole.cpp'), '-include', 'windhawk_api.h',
                        '-target', 'x86_64-w64-mingw32', '-static', '-o', win(exe), *_meta(src, 'compilerOptions').split()],
                       capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(CLANG)))
    assert p.returncode == 0, p.stderr
    exe.chmod(0o755)   # written from Windows, so it lands without the execute bit
    return lambda dll, *args: subprocess.run([str(exe), win(dll), *map(str, args)],
                                             capture_output=True, text=True, timeout=60)
