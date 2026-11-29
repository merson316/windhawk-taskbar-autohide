# Tests for tools/install-mod.ps1, the elevated half of the install. Plain
# PowerShell, no Pester: each test throws on failure. They run against a temp
# data folder and HKCU:\Software\TaskbarAutohideTest, never the real Windhawk
# or HKLM, and delete the test key afterwards.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests/install-mod.Tests.ps1
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot '..\tools\install-mod.ps1'
$root = 'HKCU:\Software\TaskbarAutohideTest'
$key = "$root\mod"
$mod = 'local@taskbar-autohide-any-edge'
$oldDll = "${mod}_1.18.0_500841.dll"
$failed = 0

function Setup {
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("taskbar-install-test-" + [guid]::NewGuid())
    $staging = Join-Path $tmp 'staging'
    $data = Join-Path $tmp 'data'
    New-Item -ItemType Directory -Force $staging, "$data\Engine\Mods\64", "$data\ModsSource" | Out-Null
    [IO.File]::WriteAllText("$data\ModsSource\$mod.wh.cpp", "// @version 1.18.0`n")
    [IO.File]::WriteAllText("$data\Engine\Mods\64\$oldDll", 'MZ old')
    if (Test-Path $root) { Remove-Item $root -Recurse -Force }
    New-Item $key -Force | Out-Null
    New-ItemProperty $key -Name Version -Value '1.18.0' | Out-Null
    New-ItemProperty $key -Name LibraryFileName -Value $oldDll | Out-Null
    New-ItemProperty $key -Name Disabled -Value 1 -PropertyType DWord | Out-Null
    New-ItemProperty $key -Name LoggingEnabled -Value 1 -PropertyType DWord | Out-Null
    New-Item "$key\Settings" -Force | Out-Null
    New-ItemProperty "$key\Settings" -Name edge -Value 'top' | Out-Null
    return @{ Tmp = $tmp; Staging = $staging; Data = $data }
}

# A staged request for $version, as windhawk_install.stage leaves it.
function Request($t, $version, $sourceVersion = $version, $dll = 'MZ new') {
    [IO.File]::WriteAllText("$($t.Staging)\request.json", "{`"version`": `"$version`"}")
    [IO.File]::WriteAllText("$($t.Staging)\mod.wh.cpp", "// ==WindhawkMod==`n// @id $mod`n// @version $sourceVersion`n")
    [IO.File]::WriteAllText("$($t.Staging)\mod.dll", $dll)
}

function Run($t) {
    & $script -Staging $t.Staging -DataDir $t.Data -RegKey $key | Out-Null
    return Get-Content -Raw "$($t.Staging)\result.json" | ConvertFrom-Json
}

function Assert($cond, $what) { if (-not $cond) { throw "failed: $what" } }

# The installed version, as Setup leaves it, still in the registry key $p.
function InstallUntouched($p) {
    Assert ($p.Version -eq '1.18.0') 'Version unchanged'
    Assert ($p.LibraryFileName -eq $oldDll) 'LibraryFileName unchanged'
}

function Unchanged($t, $r) {
    Assert (-not $r.ok) 'ok is false'
    Assert ($r.error) 'an error is given'
    InstallUntouched (Get-ItemProperty $key)
    Assert (@(Get-ChildItem "$($t.Data)\Engine\Mods\64").Count -eq 1) 'no DLL copied'
    Assert ((Get-Content -Raw "$($t.Data)\ModsSource\$mod.wh.cpp") -match '1\.18\.0') 'source unchanged'
}

function Test($name, [scriptblock]$body) {
    $t = Setup
    try {
        & $body $t
        Write-Host "PASS $name"
    } catch {
        Write-Host "FAIL ${name}: $_"
        $script:failed++
    } finally {
        if (Test-Path $root) { Remove-Item $root -Recurse -Force }
        Remove-Item $t.Tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Test 'Install keeps Disabled and Settings' {
    param($t)
    Request $t '1.19.0'
    $r = Run $t
    Assert $r.ok "ok: $($r.error)"
    $p = Get-ItemProperty $key
    Assert ($p.Version -eq '1.19.0') 'Version is 1.19.0'
    Assert ($p.LibraryFileName -match "^$([regex]::Escape($mod))_1\.19\.0_\d{6}\.dll$") "LibraryFileName $($p.LibraryFileName)"
    Assert ($r.dll -eq $p.LibraryFileName) 'result names the DLL'
    $dll = "$($t.Data)\Engine\Mods\64\$($p.LibraryFileName)"
    Assert ((Get-Content -Raw $dll) -eq 'MZ new') 'DLL copied'
    Assert (Test-Path "$($t.Data)\Engine\Mods\64\$oldDll") 'old DLL kept'
    Assert ((Get-Content -Raw "$($t.Data)\ModsSource\$mod.wh.cpp") -match '@version 1\.19\.0') 'source copied'
    Assert ($p.Disabled -eq 1) 'Disabled kept'
    Assert ($p.LoggingEnabled -eq 1) 'LoggingEnabled kept'
    Assert ((Get-ItemProperty "$key\Settings").edge -eq 'top') 'Settings kept'
    Assert (-not (Test-Path "$($t.Staging)\request.json")) 'request consumed'
}

# Requests refused with nothing installed: the test name, then Request's
# arguments after $t. The body reads $refusal from this (script) scope.
foreach ($refusal in @(
    @('older version', '1.17.0'),
    @('same version', '1.18.0'),
    @('source version mismatch', '1.19.0', '1.20.0'),
    @('empty dll', '1.19.0', '1.19.0', ''),
    @('bad version', '1.19.0-x')
)) {
    Test "Refuses $($refusal[0])" {
        param($t)
        $requestArgs = @($refusal | Select-Object -Skip 1)
        Request $t @requestArgs
        Unchanged $t (Run $t)
    }
}

Test 'Refuses missing request' {
    param($t)
    Request $t '1.19.0'
    Remove-Item "$($t.Staging)\request.json"
    Unchanged $t (Run $t)
}

Test 'Puts a newer runtime in place, keeping the old one' {
    param($t)
    $mods = "$($t.Data)\Engine\Mods\64"
    [IO.File]::WriteAllText("$mods\libc++.whl", 'libc++ old')
    [IO.File]::WriteAllText("$mods\libc++_temp1.whl", 'libc++ older')
    [IO.File]::WriteAllText("$mods\libunwind.whl", 'libunwind same')
    Request $t '1.19.0'
    [IO.File]::WriteAllText("$($t.Staging)\libc++.whl", 'libc++ new')
    [IO.File]::WriteAllText("$($t.Staging)\libunwind.whl", 'libunwind same')
    $r = Run $t
    Assert $r.ok "ok: $($r.error)"
    Assert ((Get-Content -Raw "$mods\libc++.whl") -eq 'libc++ new') 'new libc++ in place'
    Assert ((Get-Content -Raw "$mods\libc++_temp2.whl") -eq 'libc++ old') 'old libc++ kept aside'
    Assert ((Get-Content -Raw "$mods\libc++_temp1.whl") -eq 'libc++ older') "Windhawk's own temp kept"
    Assert ((Get-Content -Raw "$mods\libunwind.whl") -eq 'libunwind same') 'libunwind untouched'
    Assert (-not (Test-Path "$mods\libunwind_temp1.whl")) 'same libunwind not moved aside'
}

Test 'Refusal leaves the runtime alone' {
    param($t)
    $mods = "$($t.Data)\Engine\Mods\64"
    Request $t '1.18.0'
    [IO.File]::WriteAllText("$($t.Staging)\libc++.whl", 'libc++ new')
    $r = Run $t
    Assert (-not $r.ok) 'refused'
    Assert (-not (Test-Path "$mods\libc++.whl")) 'runtime copied on a refusal'
}

Test 'A failed runtime copy leaves the installed one in place' {
    param($t)
    $mods = "$($t.Data)\Engine\Mods\64"
    [IO.File]::WriteAllText("$mods\libc++.whl", 'libc++ old')
    Request $t '1.19.0'
    [IO.File]::WriteAllText("$($t.Staging)\libc++.whl", 'libc++ new')
    # Something holds the temporary name open, so the copy fails.
    [IO.File]::WriteAllText("$mods\libc++.whl.tmp", '')
    $lock = [IO.File]::Open("$mods\libc++.whl.tmp", 'Open', 'ReadWrite', 'None')
    try { $r = Run $t } finally { $lock.Dispose() }
    Assert (-not $r.ok) 'refused'
    Assert ($r.error -match 'cannot copy libc\+\+\.whl') "error: $($r.error)"
    Assert ((Get-Content -Raw "$mods\libc++.whl") -eq 'libc++ old') 'installed runtime kept'
    Assert (-not (Test-Path "$mods\libc++_temp1.whl")) 'old runtime moved aside'
    Assert ((Get-ItemProperty $key).Version -eq '1.18.0') 'Version unchanged'
}

Test 'A failed final rename puts the old runtime back' {
    param($t)
    $mods = "$($t.Data)\Engine\Mods\64"
    [IO.File]::WriteAllText("$mods\libc++.whl", 'libc++ old')
    Request $t '1.19.0'
    [IO.File]::WriteAllText("$($t.Staging)\libc++.whl", 'libc++ new')
    # Shadows the cmdlet for the script run from here: moving the new
    # runtime into place fails, every other move goes through.
    function Move-Item {
        param([string]$LiteralPath, [Parameter(Position = 0)][string]$Path,
              [Parameter(Position = 1)][string]$Destination, [switch]$Force)
        if ($LiteralPath -and $Path -and -not $Destination) { $Destination = $Path; $Path = '' }
        $src = if ($LiteralPath) { $LiteralPath } else { $Path }
        if ($src -like '*.whl.tmp') { throw 'injected rename failure' }
        Microsoft.PowerShell.Management\Move-Item -LiteralPath $src -Destination $Destination -Force:$Force
    }
    $r = Run $t
    Assert (-not $r.ok) 'refused'
    Assert ($r.error -match 'cannot put libc\+\+\.whl in place') "error: $($r.error)"
    Assert ((Get-Content -Raw "$mods\libc++.whl") -eq 'libc++ old') 'old runtime back in place'
    Assert (-not (Test-Path "$mods\libc++_temp1.whl")) 'old runtime left aside'
    Assert ((Get-ItemProperty $key).Version -eq '1.18.0') 'Version unchanged'
}

# A staged request to change settings only, as tools/set-mod-settings.py leaves it.
function SettingsRequest($t, $json) {
    [IO.File]::WriteAllText("$($t.Staging)\request.json", "{`"settings`": $json}")
}

Test 'Settings request writes the values and tells Windhawk' {
    param($t)
    New-ItemProperty "$key\Settings" -Name hideDelayMs -Value 0 -PropertyType DWord | Out-Null
    SettingsRequest $t '{"hideDelayMs": 800, "hideFully": 0}'
    $r = Run $t
    Assert ($r.ok) "ok: $($r.error)"
    $s = Get-ItemProperty "$key\Settings"
    Assert ($s.hideDelayMs -eq 800) 'hideDelayMs written'
    Assert ($s.hideFully -eq 0) 'hideFully written'
    Assert ($s.edge -eq 'top') 'other settings left alone'
    $p = Get-ItemProperty $key
    Assert ($p.SettingsChangeTime -gt 0) 'SettingsChangeTime set'
    InstallUntouched $p
    Assert (@(Get-ChildItem "$($t.Data)\Engine\Mods\64").Count -eq 1) 'no DLL copied'
    Assert (-not (Test-Path "$($t.Staging)\request.json")) 'request read once'
}

Test 'Settings request refuses a name that is not a setting name' {
    param($t)
    SettingsRequest $t '{"..\\Disabled": 0}'
    $r = Run $t
    Assert (-not $r.ok) 'refused'
    Assert ($r.error -match 'setting name') "error: $($r.error)"
    Assert (-not (Get-ItemProperty $key).SettingsChangeTime) 'nothing announced'
}

Test 'Settings request refuses a value that is not a whole number' {
    param($t)
    SettingsRequest $t '{"hideDelayMs": "calc.exe", "hideFully": 0}'
    $r = Run $t
    Assert (-not $r.ok) 'refused'
    Assert ($r.error -match 'whole number') "error: $($r.error)"
    Assert ($null -eq (Get-ItemProperty "$key\Settings").hideFully) 'nothing written'
}

Test 'Disabled request switches the mod off and on and touches nothing else' {
    param($t)
    [IO.File]::WriteAllText("$($t.Staging)\request.json", '{"disabled": 0}')
    $r = Run $t
    Assert ($r.ok) "ok: $($r.error)"
    $p = Get-ItemProperty $key
    Assert ($p.Disabled -eq 0) 'Disabled cleared'
    InstallUntouched $p
    [IO.File]::WriteAllText("$($t.Staging)\request.json", '{"disabled": 1}')
    $r = Run $t
    Assert ($r.ok) "ok: $($r.error)"
    Assert ((Get-ItemProperty $key).Disabled -eq 1) 'Disabled set'
}

Test 'Disabled request refuses anything but 0 or 1' {
    param($t)
    [IO.File]::WriteAllText("$($t.Staging)\request.json", '{"disabled": 7}')
    $r = Run $t
    Assert (-not $r.ok) 'refused'
    Assert ((Get-ItemProperty $key).Disabled -eq 1) 'Disabled unchanged'
}

# Requests for more than one thing, or for nothing: the test name, then the
# request. Each is refused, and none of it is applied.
foreach ($mixed in @(
    @('version and settings', '{"version": "1.19.0", "settings": {"hideFully": 0}}'),
    @('version and switch', '{"version": "1.19.0", "disabled": 0}'),
    @('settings and switch', '{"settings": {"hideFully": 0}, "disabled": 0}'),
    @('empty request', '{}')
)) {
    Test "Refuses $($mixed[0])" {
        param($t)
        Request $t '1.19.0'
        [IO.File]::WriteAllText("$($t.Staging)\request.json", $mixed[1])
        $r = Run $t
        Assert ($r.error -match 'exactly one') "error: $($r.error)"
        Unchanged $t $r
        $p = Get-ItemProperty $key
        Assert ($p.Disabled -eq 1) 'Disabled unchanged'
        Assert (-not $p.SettingsChangeTime) 'nothing announced'
        Assert ($null -eq (Get-ItemProperty "$key\Settings").hideFully) 'no setting written'
    }
}

if ($failed) { Write-Host "$failed failed"; exit 1 }
Write-Host 'all passed'
