# What tools/test-taskbars.ps1 and tools/measure-taskbars.ps1 share. Each
# dot-sources it: . (Join-Path $PSScriptRoot 'taskbar-common.ps1')
# Windows PowerShell 5.1 and PowerShell 7 both run it.

# Compiles the C# both scripts use: tools/taskbar-native.cs and the two
# scripts' own classes, TaskbarMeasure and TaskbarDriver, into one assembly.
# All three every time, so that either script can run after the other in the
# same session: a second compile of the same source is a no-op, while one
# that left TaskbarNative out would be refused as a second TaskbarNative.
function Import-TaskbarTypes {
    $files = 'taskbar-native.cs', 'measure-taskbars.cs', 'test-taskbars.cs' |
        ForEach-Object { Join-Path $PSScriptRoot $_ }
    # PowerShell 7 adds no default references once any are given.
    $refs = if ($PSVersionTable.PSEdition -eq 'Core') {
        'System.Runtime', 'System.Collections', 'System.Runtime.InteropServices', 'System.Threading.Thread',
        'System.Drawing.Common', 'System.Drawing.Primitives'
    } else { 'System.Drawing' }
    Add-Type -Path $files -ReferencedAssemblies $refs
}

# Whether the mod's DLL is loaded in Explorer.
function Mod-Loaded {
    foreach ($p in Get-Process explorer -ErrorAction SilentlyContinue) {
        try { if ($p.Modules | Where-Object { $_.ModuleName -like '*taskbar-autohide-any-edge*' }) { return $true } } catch { }
    }
    return $false
}

# The file version of taskbar.dll, the build the mod has to match.
function Taskbar-DllVersion { (Get-Item "$env:WINDIR\System32\taskbar.dll").VersionInfo.FileVersionRaw.ToString() }
