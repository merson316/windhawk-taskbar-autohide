# Drives the taskbars on this PC and checks what they do, in place of testing
# by hand. It moves the pointer, presses Win and Win+A, and (only with -Edges)
# moves the taskbar to other edges, then puts the pointer and the edge back.
#
#   .\tools\test-taskbars.ps1 -Snapshot          look only: touches nothing
#   .\tools\test-taskbars.ps1                    the current edge
#   .\tools\test-taskbars.ps1 -Edges 3,0,1,2     each edge in turn (0 left,
#                                                1 top, 2 right, 3 bottom),
#                                                then back to where it began
#   .\tools\test-taskbars.ps1 -Out run.json      also write every result and
#                                                every animation trace
#   .\tools\test-taskbars.ps1 -Only reveal       scenarios whose name matches
#
# Keep your hands off the mouse while it runs. Moving the mouse stops the run
# and puts things back. It needs "Automatically hide the taskbar" on; it works
# with the mod enabled or disabled and says which it found (with the mod off,
# Windows hides the taskbar on the bottom edge only, and the hide and reveal
# checks are skipped elsewhere).
#
# What it checks, per edge and per taskbar:
#   edge      Windows reports the edge asked for, and still does 3 s later;
#             every taskbar sits on that edge of its own display
#   hide      with the pointer away each taskbar hides, and no part of it
#             shows on another display at any moment (issue #11)
#   reveal    the pointer at the display's edge brings it back whole, at its
#             display's DPI, in one movement: no step back, no jump, no stall
#   start     Win opens Start inside a display, the taskbar stays up while it
#             is open and hides after it closes
#   quick     Win+A opens Quick Settings inside a display and the taskbar
#             stays up while it is open (issue #10)
#   toggle    the mod switched off: every taskbar is back where Windows keeps
#             it, with nothing of the mod's left on it; switched on again:
#             they hide and come back as before
#   restart   Explorer restarted: the taskbars hide again and come back
#             (-Restart only: it closes your File Explorer windows)
#   flash     a button flashing for about 15 s (a Notepad the run opens and
#             closes): each taskbar comes up once and hides again while the
#             flashing goes on (issue #9)
#
# What it cannot see: what is drawn inside the taskbar (icons, their size on
# screen, a transparent frame). It measures windows, not pixels.
#
# All coordinates are physical pixels of the virtual desktop.

param(
    [switch]$Snapshot,
    [string]$Edges = "",
    [string]$Only = "",
    [string]$Out = "",
    [int]$SettleMs = 3000,
    [switch]$Restart
)

# The C# is in tools/taskbar-native.cs and tools/test-taskbars.cs.
. (Join-Path $PSScriptRoot 'taskbar-common.ps1')
Import-TaskbarTypes

$EdgeName = @('left', 'top', 'right', 'bottom')
# A string, split here: powershell -File hands "3,0,1,2" over as one value.
$EdgeList = @($Edges -split '[ ,]+' | Where-Object { $_ -ne '' } | ForEach-Object { [int]$_ })
if ($EdgeList | Where-Object { $_ -lt 0 -or $_ -gt 3 }) { Write-Host "-Edges takes 0 to 3" -ForegroundColor Red; exit 2 }
$results = New-Object System.Collections.ArrayList
$traces = New-Object System.Collections.ArrayList

function Describe($b) {
    "{0,-22} ({1},{2},{3},{4}) showing {5}/{6} px, {7} px on other displays, content at ({8},{9}){10}, dpi {11} (display {12}){13}" -f `
        $b.Name, $b.Left, $b.Top, $b.Right, $b.Bottom, $b.Showing, $b.Thickness, $b.Spill, $b.ContentDx, $b.ContentDy,
        $(if ($b.ContentVisible) { "" } else { " hidden" }), $b.Dpi, $b.HomeDpi,
        ($(if ($b.Topmost) { "" } else { ", NOT topmost" }) + $(if ($b.Region) { ", region $($b.Region)" } else { "" }) + $(if ($b.Cloaked) { ", cloaked" } else { "" }) + $(if ($b.Visible) { "" } else { ", not visible" }))
}

function Result($status, $name, $detail) {
    [void]$results.Add([ordered]@{ status = $status; name = $name; detail = $detail })
    $colour = @{ PASS = 'Green'; FAIL = 'Red'; SKIP = 'DarkYellow' }[$status]
    Write-Host ("{0}  {1}" -f $status, $name) -ForegroundColor $colour -NoNewline
    if ($detail) { Write-Host ("  -- " + $detail) } else { Write-Host "" }
}
function Check($name, $ok, $detail) { Result $(if ($ok) { 'PASS' } else { 'FAIL' }) $name $detail }
# Changes the edge the way Settings does: the stored value first (the Settings
# handler in every process watches it and repeats it to the taskbar whenever
# anything under that key changes), then the message itself. Sending only the
# message leaves the stored value behind, and the next repeat moves the
# taskbar back.
function Set-Edge($e) {
    Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -Name TaskbarLocation -Value ([int]$e) -Type DWord
    return [TaskbarDriver]::SetEdge([uint32]$e)
}

$ModKey = 'HKLM:\SOFTWARE\Windhawk\Engine\Mods\local@taskbar-autohide-any-edge'

# One of the mod's settings as stored now, or $default where it is not set.
function Mod-Setting($name, $default) {
    $v = (Get-ItemProperty "$ModKey\Settings" -ErrorAction SilentlyContinue).$name
    if ($null -eq $v) { return $default }
    return [int]$v
}

# The mod's "Hide completely" setting: on unless it was turned off.
function Hide-Fully { (Mod-Setting hideFully 1) -ne 0 }

function Hide-Delay { Mod-Setting hideDelayMs 0 }

function Wanted($name) { -not $Only -or $name -match $Only }

function Guard {
    if (-not [TaskbarDriver]::DesktopThere()) { throw "the PC is locked: stopping" }
    if ([TaskbarDriver]::PointerTaken()) { throw "the mouse was moved: stopping" }
}
function Wait($ms) {
    $until = [DateTime]::UtcNow.AddMilliseconds($ms)
    while ([DateTime]::UtcNow -lt $until) { Guard; Start-Sleep -Milliseconds 50 }
}
function Monitor-Named($device) { [TaskbarDriver]::Monitors() | Where-Object { $_.Device -eq $device } }

# A point no taskbar reacts to: the middle of the given display.
function Park($m) { [TaskbarDriver]::MoveTo([int](($m.Left + $m.Right) / 2), [int](($m.Top + $m.Bottom) / 2)) }
function Park-Primary($mons) { Park ($mons | Where-Object { $_.Primary }) }

# A resting place on a display that is not this taskbar's, where there is one,
# so that leaving is unmistakable; else $m, the taskbar's own.
function Away-From($mons, $b, $m) {
    $away = $mons | Where-Object { $_.Device -ne $b.Home } | Select-Object -First 1
    if (-not $away) { $away = $m }
    return $away
}

# A pixel on the display's edge the taskbar is on.
# A quarter of the way along, not the middle: with centred icons the middle is
# over a button, and its tooltip then fades in over the strip of screen the
# run looks at.
function Touch-Edge($m, $edge) {
    $cx = [int]($m.Left + ($m.Right - $m.Left) / 4); $cy = [int]($m.Top + ($m.Bottom - $m.Top) / 4)
    switch ($edge) {
        0 { [TaskbarDriver]::MoveTo($m.Left, $cy) }
        1 { [TaskbarDriver]::MoveTo($cx, $m.Top) }
        2 { [TaskbarDriver]::MoveTo($m.Right - 1, $cy) }
        3 { [TaskbarDriver]::MoveTo($cx, $m.Bottom - 1) }
    }
}

# Reads one movement out of a trace and says what is wrong with it.
function Judge-Trace($name, $trace, $from, $to, $homeDpi) {
    [void]$traces.Add([ordered]@{ name = $name; samples = $trace })
    $last = $trace[$trace.Count - 1]
    $faults = @()
    if ([Math]::Abs($last.Showing - $to) -gt 2) { $faults += "ended showing $($last.Showing) px, wanted $to" }
    $spill = ($trace | Measure-Object -Property Spill -Maximum).Maximum
    if ($spill -gt 0) { $faults += "$spill px showed on another display" }
    $wrongDpi = $trace | Where-Object { $homeDpi -and $_.Dpi -ne $homeDpi } | Select-Object -First 1
    if ($wrongDpi) { $faults += "window at dpi $($wrongDpi.Dpi), its display is $homeDpi" }

    # The movement: from the first change to the last.
    $moves = @($trace | Select-Object -Skip 1)
    $dir = [Math]::Sign($to - $from)
    $dist = [Math]::Abs($to - $from)
    $back = 0; $jump = 0; $prev = $trace[0]
    foreach ($s in $moves) {
        # A sample where the window claims far more than the screen shows is
        # the region being swapped between two steps, caught mid-way (seen
        # once: one 4 ms sample of 48 px with 17 drawn). What stays wrong is
        # caught by the checks on what is drawn.
        if ($s.Drawn -ge 0 -and ($s.Showing - $s.Drawn) * 3 -gt $last.Showing + $trace[0].Showing + $dist) { continue }
        $d = ($s.Showing - $prev.Showing) * $dir
        # Up to 2 px: on the bottom edge Windows puts its own 2 px region on
        # for a few ms after a hide, before the mod's is back.
        if ($d -lt -2) { $back = [Math]::Max($back, -$d) }
        if ($d -gt $jump) { $jump = $d }
        $prev = $s
    }
    $steps = @($moves | Where-Object { $_.Showing -ne $from }).Count
    $ms = if ($moves.Count) { [int]($moves[$moves.Count - 1].Ms - $moves[0].Ms) } else { 0 }
    if ($back) { $faults += "went back $back px mid-way" }
    if ($dist -gt 8) {
        if ($jump -gt $dist * 0.6) { $faults += "jumped $jump of $dist px in one step (not animated)" }
        if ($ms -gt 800) { $faults += "took $ms ms" }
    }
    # What was drawn, where the trace looked at the screen.
    $drawnNote = ""
    if ($last.Drawn -ge 0) {
        $half = [int]($dist / 2)
        $peak = ($trace | Measure-Object -Property Drawn -Maximum).Maximum
        if ($dir -gt 0) {
            if ($last.Drawn -lt $half) { $faults += "the window is in view but only $($last.Drawn) px of taskbar is drawn" }
        } elseif ($dist -gt 8) {
            if ($peak -lt $half) { $faults += "nothing was drawn to hide (at most $peak px)" }
            else {
                # Gone from the screen while the window still had most of the way to go.
                # Only while it slides: once hidden, the window's region can be
                # off for an instant with the content slid away and nothing
                # drawn (Windows swapping its own region on the bottom edge).
                $sliding = @(); foreach ($x in $trace) { if ($x.Showing -le 2) { break }; $sliding += $x }
                $gone = $sliding | Where-Object { $_.Drawn -le 2 -and $_.Showing -gt $dist * 0.6 } | Select-Object -First 1
                if ($gone) { $faults += "vanished from the screen with $($gone.Showing) px of window still in view (not a slide)" }
            }
            if ($last.Drawn -gt 4) { $faults += "$($last.Drawn) px still drawn at the end" }
        }
        $levels = @($trace | ForEach-Object { $_.Drawn } | Select-Object -Unique).Count
        $drawnNote = ", drawn $($trace[0].Drawn)->$($last.Drawn) px in $levels levels"
    }
    $summary = "$from->$($last.Showing) px in $ms ms, $steps steps, largest $jump px$drawnNote"
    if ($faults.Count) { Result 'FAIL' $name ($summary + ": " + ($faults -join "; ")) }
    else { Result 'PASS' $name $summary }
}

function Bar-Named($name) { [TaskbarDriver]::Bars() | Where-Object { $_.Name -eq $name } }

# The names of the taskbars that are on a display.
function Placed-Names { [TaskbarDriver]::Bars() | Where-Object { $_.Home -ne "" } | ForEach-Object { $_.Name } }

# Follows a taskbar until it is hidden (within 2 px), allowing for the mod's
# hide delay. The comma keeps the trace a list, as Trace returns it.
function Trace-Hide($hwnd, $stableMs = 400) { return ,[TaskbarDriver]::Trace($hwnd, 0, 2, $stableMs, 6000 + (Hide-Delay)) }

function Test-Edge($edge, $changed) {
    $en = $EdgeName[$edge]
    $mons = [TaskbarDriver]::Monitors()
    $primary = $mons | Where-Object { $_.Primary }
    $mod = Mod-Loaded

    if (Wanted "edge") {
        $now = [TaskbarDriver]::Edge()
        Check "$en/edge/reported" ($now -eq $edge) "Windows reports $($EdgeName[$now])"
        if ($changed) {
            Wait 3000
            $now = [TaskbarDriver]::Edge()
            Check "$en/edge/stays" ($now -eq $edge) "3 s later Windows reports $($EdgeName[$now])"
        }
        foreach ($b in [TaskbarDriver]::Bars()) {
            Check "$en/edge/placed/$($b.Name)" ($b.Home -ne "") (Describe $b)
        }
    }
    if ([TaskbarDriver]::Edge() -ne $edge) { Result 'SKIP' "$en/hide, reveal, start, quick" "the taskbar is not on this edge"; return }

    $canHide = $mod -or $edge -eq 3
    if (-not $canHide) { Result 'SKIP' "$en/hide, reveal" "the mod is off, and Windows only hides on the bottom edge" }

    $names = @(Placed-Names)

    if ($canHide -and (Wanted "hide|reveal")) {
        foreach ($name in $names) {
            $b = Bar-Named $name
            if (-not $b) { Result 'FAIL' "$en/reveal/$name" "the taskbar is gone"; continue }
            $m = Monitor-Named $b.Home
            $away = Away-From $mons $b $m

            Park $away
            $t = Trace-Hide $b.Hwnd
            Guard
            $start = $t[0].Showing
            if (Wanted "hide") { Judge-Trace "$en/hide/$name (settle)" $t $start 0 $b.HomeDpi }
            # Hidden now: what the display shows without it, for the looks
            # at the screen that follow.
            Start-Sleep -Milliseconds 300
            if ($t[$t.Count - 1].Showing -le 2) { [void][TaskbarDriver]::Remember($b.Hwnd, $edge, $m, $b.Thickness) }

            Touch-Edge $m $edge
            $t = [TaskbarDriver]::Trace($b.Hwnd, $b.Thickness, 0, 400, 4000)
            Guard
            if (Wanted "reveal") {
                Judge-Trace "$en/reveal/$name" $t $t[0].Showing $b.Thickness $b.HomeDpi
                $shown = Bar-Named $name
                if ($shown) {
                    Check "$en/reveal/$name/content" ($shown.ContentFills -and $shown.ContentVisible) (Describe $shown)
                    Check "$en/reveal/$name/topmost" $shown.Topmost ""
                }
            }

            Park $away
            $t = Trace-Hide $b.Hwnd
            Guard
            if (Wanted "hide") {
                Judge-Trace "$en/hide/$name" $t $t[0].Showing 0 $b.HomeDpi
                # With the mod and its "Hide completely" setting, no line of
                # taskbar is left along the edge.
                if ($mod -and (Hide-Fully)) {
                    $left = $t[$t.Count - 1].Showing
                    Check "$en/hide/$name/no line left" ($left -eq 0) "$left px still in view"
                }
                # The mod's "Hide delay": the taskbar stays whole for that
                # long after the pointer has left it.
                $delay = Hide-Delay
                if ($mod -and $delay -gt 0) {
                    $whole = $t[0].Showing
                    $began = $t | Where-Object { $_.Showing -lt $whole } | Select-Object -First 1
                    $at = if ($began) { [int]$began.Ms } else { -1 }
                    Check "$en/hide/$name/waits the hide delay" ($at -ge $delay - 150 -and $at -le $delay + 2500) "set to $delay ms; began to hide after $at ms"
                }
            }
        }
    }

    $main = Bar-Named "primary"
    if ($main -and (Wanted "start")) {
        Park $primary
        Wait 1500
        [TaskbarDriver]::Keys([uint16[]]@(0x5B))          # Win
        Wait 1500
        $start = @([TaskbarDriver]::Panels("Windows.UI.Core.CoreWindow", "Start") | Where-Object { $_.Showing })
        if ($start.Count -eq 0) { Result 'SKIP' "$en/start" "no Start window found showing" }
        else {
            $p = $start[0]
            Check "$en/start/inside a display" ($p.Inside -ne "") ("Start at ({0},{1},{2},{3})" -f $p.Left, $p.Top, $p.Right, $p.Bottom)
            Wait 2000
            $b = Bar-Named "primary"
            Check "$en/start/taskbar stays up" ($b.Showing -eq $b.Thickness) (Describe $b)
        }
        [TaskbarDriver]::Keys([uint16[]]@(0x1B))          # Esc
        if ($canHide) {
            $t = Trace-Hide $main.Hwnd
            Judge-Trace "$en/start/hides after" $t $t[0].Showing 0 $main.HomeDpi
        }
    }

    if ($main -and (Wanted "quick")) {
        # As in issue #10: the taskbar is up, Quick Settings opens, the
        # pointer leaves the taskbar. It must stay up while the panel is open.
        if ($canHide) {
            Touch-Edge $primary $edge
            [void][TaskbarDriver]::Trace($main.Hwnd, $main.Thickness, 0, 300, 3000)
        }
        [TaskbarDriver]::Keys([uint16[]]@(0x5B, 0x41))    # Win+A
        Wait 800
        Park $primary
        Wait 1200
        $qs = @([TaskbarDriver]::Panels("ControlCenterWindow", [NullString]::Value) | Where-Object { $_.Showing })
        if ($qs.Count -eq 0) { Result 'SKIP' "$en/quick" "no Quick Settings window found showing" }
        else {
            $p = $qs[0]
            Check "$en/quick/inside a display" ($p.Inside -ne "") ("Quick Settings at ({0},{1},{2},{3})" -f $p.Left, $p.Top, $p.Right, $p.Bottom)
            Wait 3000
            $b = Bar-Named "primary"
            Check "$en/quick/taskbar stays up" ($b.Showing -eq $b.Thickness) (Describe $b)
        }
        [TaskbarDriver]::Keys([uint16[]]@(0x1B))
        Wait 500
        $still = @([TaskbarDriver]::Panels("ControlCenterWindow", [NullString]::Value) | Where-Object { $_.Showing })
        if ($still.Count) { [TaskbarDriver]::Keys([uint16[]]@(0x5B, 0x41)) }
        if ($canHide) {
            $t = Trace-Hide $main.Hwnd
            Judge-Trace "$en/quick/hides after" $t $t[0].Showing 0 $main.HomeDpi
        }
    }

    if ($canHide -and (Wanted "flash")) { Test-Flash $edge }
    if ($mod -and (Wanted "toggle")) { Test-Toggle $edge }
    if ($Restart -and $mod -and (Wanted "restart")) { Test-Restart $edge }
}

# Asks the elevated install task for something only it may do (switching the
# mod off or on). The task runs tools/install-mod.ps1 from its staging folder.
function Ask-Elevated($request) {
    $staging = Join-Path $env:LOCALAPPDATA 'taskbar-autohide\install'
    New-Item -ItemType Directory -Force $staging | Out-Null
    Remove-Item (Join-Path $staging 'result.json'), (Join-Path $staging 'request.json') -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $PSScriptRoot 'install-mod.ps1') (Join-Path $staging 'install-mod.ps1') -Force
    [IO.File]::WriteAllText((Join-Path $staging 'request.json'), ($request | ConvertTo-Json -Compress))
    & schtasks.exe /run /tn WindhawkTaskbarModInstall 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { return "the WindhawkTaskbarModInstall task could not be started" }
    for ($i = 0; $i -lt 150; $i++) {
        Start-Sleep -Milliseconds 200
        $path = Join-Path $staging 'result.json'
        if (Test-Path $path) {
            try { $r = Get-Content -Raw $path | ConvertFrom-Json } catch { continue }
            if ($r.ok) { return $null }
            return "refused: $($r.error)"
        }
    }
    return "the install task did not answer"
}

function Wait-For([scriptblock]$cond, $ms) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while ($sw.ElapsedMilliseconds -lt $ms) {
        if (& $cond) { return [int]$sw.ElapsedMilliseconds }
        Start-Sleep -Milliseconds 100
    }
    return -1
}

# Every taskbar hidden, then each one brought back by the pointer.
function Check-Hides-And-Returns($label, $edge, $waitMs) {
    $mons = [TaskbarDriver]::Monitors()
    Park-Primary $mons
    $took = Wait-For { @([TaskbarDriver]::Bars() | Where-Object { $_.Home -eq "" -or $_.Showing -gt 2 }).Count -eq 0 } $waitMs
    $bars = [TaskbarDriver]::Bars()
    Check "$label/taskbars hide" ($took -ge 0) $(if ($took -ge 0) { "after $took ms" } else { ($bars | ForEach-Object { Describe $_ }) -join " | " })
    if ($took -lt 0) { return }
    foreach ($b in $bars) {
        $m = Monitor-Named $b.Home
        Touch-Edge $m $edge
        $t = [TaskbarDriver]::Trace($b.Hwnd, $b.Thickness, 0, 300, 4000)
        $shown = Bar-Named $b.Name
        Check "$label/$($b.Name) comes back" ($shown -and $shown.Showing -eq $shown.Thickness -and $shown.ContentFills -and $shown.ContentVisible -and $shown.Dpi -eq $shown.HomeDpi) $(if ($shown) { Describe $shown } else { "gone" })
        $away = Away-From $mons $b $m
        Park $away
        [void](Trace-Hide $b.Hwnd 300)
    }
}

# The mod switched off and on again.
function Test-Toggle($edge) {
    $en = $EdgeName[$edge]
    $mons = [TaskbarDriver]::Monitors()
    Park-Primary $mons
    Wait 2500
    $err = Ask-Elevated @{ disabled = 1 }
    if ($err) { Result 'SKIP' "$en/toggle" $err; return }
    try {
        $took = Wait-For { -not (Mod-Loaded) } 15000
        Check "$en/toggle/off: the mod unloads" ($took -ge 0) "after $took ms"
        Start-Sleep -Milliseconds 2500
        foreach ($b in [TaskbarDriver]::Bars()) {
            # Without the mod Windows hides a taskbar on the bottom edge only.
            $asWindows = $b.Home -ne "" -and $b.ContentDx -eq 0 -and $b.ContentDy -eq 0 -and $b.Spill -eq 0 -and
                ($(if ($edge -eq 3) { $b.Showing -le 2 -or $b.Showing -eq $b.Thickness } else { $b.Showing -eq $b.Thickness -and $b.ContentVisible -and -not $b.Region }))
            Check "$en/toggle/off: $($b.Name) is as Windows keeps it" $asWindows (Describe $b)
        }
    } finally {
        $err = Ask-Elevated @{ disabled = 0 }
        if ($err) { Result 'FAIL' "$en/toggle/on" "the mod is still switched off: $err" }
    }
    $took = Wait-For { Mod-Loaded } 15000
    Check "$en/toggle/on: the mod loads" ($took -ge 0) "after $took ms"
    if ($took -ge 0) { Check-Hides-And-Returns "$en/toggle/on" $edge 12000 }
}

# Explorer restarted. Off the bottom edge Windows reports auto-hide off for
# up to a minute or so after it starts, and the taskbars hide once it settles.
function Test-Restart($edge) {
    $en = $EdgeName[$edge]
    Stop-Process -Name explorer -Force
    $took = Wait-For { @([TaskbarDriver]::Bars()).Count -gt 0 -and (Mod-Loaded) } 40000
    if ($took -lt 0 -and -not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer }
    Check "$en/restart/Explorer and the mod are back" ($took -ge 0) "after $took ms"
    if ($took -lt 0) { return }
    Start-Sleep -Milliseconds 3000
    Check-Hides-And-Returns "$en/restart" $edge $(if ($env:HARNESS_RESTART_WAIT) { [int]$env:HARNESS_RESTART_WAIT } else { 120000 })
}

# A flashing button, for about 15 s. Counts how often each taskbar comes up
# and whether it is hidden again while the flashing still goes on.
function Test-Flash($edge) {
    $en = $EdgeName[$edge]
    $mons = [TaskbarDriver]::Monitors()
    Park-Primary $mons
    Wait 2500
    $names = @(Placed-Names)
    $up = @{}; $count = @{}; $firstUp = @{}; $downAt = @{}
    foreach ($n in $names) { $up[$n] = $false; $count[$n] = 0 }
    $notepads = @(Get-Process -Name Notepad -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    $said = [IO.Path]::GetTempFileName()
    $flash = Start-Process powershell -WindowStyle Hidden -PassThru -RedirectStandardOutput $said -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'flash-taskbar.ps1'), '-Wait', '1', '-Count', '12')
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
    while ($sw.ElapsedMilliseconds -lt 40000) {
        Guard
        foreach ($b in [TaskbarDriver]::Bars()) {
            if (-not $up.ContainsKey($b.Name)) { continue }
            $isUp = $b.Showing * 2 -gt $b.Thickness
            if ($isUp -and -not $up[$b.Name]) {
                $count[$b.Name]++
                if (-not $firstUp.ContainsKey($b.Name)) { $firstUp[$b.Name] = $sw.ElapsedMilliseconds }
            }
            if (-not $isUp -and $up[$b.Name] -and -not $downAt.ContainsKey($b.Name)) { $downAt[$b.Name] = $sw.ElapsedMilliseconds }
            $up[$b.Name] = $isUp
        }
        Start-Sleep -Milliseconds 40
    }
    } finally {
        if (-not $flash.HasExited) { $flash | Stop-Process -Force -ErrorAction SilentlyContinue }
        Get-Process -Name Notepad -ErrorAction SilentlyContinue | Where-Object { $notepads -notcontains $_.Id } | Stop-Process -Force -ErrorAction SilentlyContinue
    }
    $told = ((Get-Content $said -ErrorAction SilentlyContinue) -join ' / '); Remove-Item $said -ErrorAction SilentlyContinue
    if (-not ($names | Where-Object { $count[$_] -gt 0 })) { Result 'SKIP' "$en/flash" "no taskbar came up. The flash script said: $told"; return }
    foreach ($n in $names) {
        $detail = "came up $($count[$n]) time(s)"
        if ($firstUp.ContainsKey($n)) { $detail += ", first at $([int]$firstUp[$n]) ms" }
        if ($downAt.ContainsKey($n)) { $detail += ", hidden again $([int]($downAt[$n] - $firstUp[$n])) ms later" }
        elseif ($count[$n]) { $detail += ", never hid again in 40 s" }
        Check "$en/flash/$n/once" ($count[$n] -eq 1) $detail
        if ($count[$n]) { Check "$en/flash/$n/hides while it flashes" ($downAt.ContainsKey($n) -and ($downAt[$n] - $firstUp[$n]) -lt 8000) $detail }
    }
    Wait 3000
}

# ------------------------------------------------------------------ the run

$dll = Taskbar-DllVersion
$edge0 = [TaskbarDriver]::Edge()
"taskbar.dll {0}   mod loaded: {1}   auto-hide: {2}   edge: {3}" -f $dll, (Mod-Loaded), ([TaskbarDriver]::AutoHide()), $EdgeName[$edge0]
foreach ($m in [TaskbarDriver]::Monitors()) {
    "  {0,-10} ({1},{2},{3},{4}) dpi {5}{6}" -f $m.Device, $m.Left, $m.Top, $m.Right, $m.Bottom, $m.Dpi, $(if ($m.Primary) { "  primary" } else { "" })
}
foreach ($b in [TaskbarDriver]::Bars()) { "  " + (Describe $b) }
""
if ($Snapshot) { return }

# Off the bottom edge, without the mod, Windows answers "off" whatever the
# setting is. The stored setting is the one that counts.
$stored = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3' -ErrorAction SilentlyContinue).Settings
$autoHideSet = [TaskbarDriver]::AutoHide() -or ($stored -and ($stored[8] -band 1))
if (-not $autoHideSet) {
    Write-Host "Auto-hide is off. Turn on 'Automatically hide the taskbar' first." -ForegroundColor Red
    exit 2
}

$pointer0 = [TaskbarDriver]::Pointer()
$stopped = $null
[TaskbarDriver]::StayAwake($true)
try {
    if ($EdgeList.Count -eq 0) {
        Test-Edge $edge0 $false
    } else {
        foreach ($e in $EdgeList) {
            Guard
            $changed = [TaskbarDriver]::Edge() -ne $e
            if ($changed) {
                if (-not (Set-Edge $e)) { Result 'FAIL' "$($EdgeName[$e])/edge/asked" "the taskbar did not answer"; continue }
                Wait $SettleMs
            }
            Test-Edge $e $changed
        }
    }
} catch {
    $stopped = "$_"
    Write-Host "Stopped: $stopped" -ForegroundColor Red
} finally {
    if ([TaskbarDriver]::Edge() -ne $edge0) {
        [void](Set-Edge $edge0)
        Start-Sleep -Milliseconds 1500
        "edge put back to {0}: Windows reports {1}" -f $EdgeName[$edge0], $EdgeName[[TaskbarDriver]::Edge()]
    }
    if (-not $stopped) { [TaskbarDriver]::MoveTo($pointer0[0], $pointer0[1]) }
    [TaskbarDriver]::StayAwake($false)
}

$fail = @($results | Where-Object { $_.status -eq 'FAIL' }).Count
$pass = @($results | Where-Object { $_.status -eq 'PASS' }).Count
$skip = @($results | Where-Object { $_.status -eq 'SKIP' }).Count
""
"{0} passed, {1} failed, {2} skipped{3}" -f $pass, $fail, $skip, $(if ($stopped) { " (run stopped early)" } else { "" })
if ($Out) {
    [ordered]@{
        time = (Get-Date).ToString('o'); taskbarDll = $dll; modLoaded = (Mod-Loaded)
        stopped = $stopped; results = $results; traces = $traces
    } | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 $Out
    "written to $Out"
}
if ($fail -or $stopped) { exit 1 }
