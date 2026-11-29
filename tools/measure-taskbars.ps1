# Measure where Windows puts each taskbar, and at which DPI, on this monitor
# layout. Read-only: it moves nothing and changes no setting.
#
# The question it answers (issue #11): when an auto-hidden taskbar sits on an
# edge with another display beyond it, does Windows park the hidden window
# mostly on that other display, and does the window then take that display's
# DPI? Run it with the mod disabled to see what Windows does on its own, then
# with the mod enabled to see what the mod changes.
#
# From a PowerShell prompt in the repo root:
#
#   .\tools\measure-taskbars.ps1                 one snapshot
#   .\tools\measure-taskbars.ps1 -Watch 30       30 s, a line whenever a taskbar
#                                                moves, changes DPI or visibility
#   .\tools\measure-taskbars.ps1 -Watch 30 -Out measure.jsonl
#   .\tools\measure-taskbars.ps1 -Class ControlCenterWindow -Watch 30
#                                                also every top-level window of
#                                                that class (Quick Settings)
#
# For the experiment:
#   1. Settings > Personalisation > Taskbar > Taskbar behaviours: turn on
#      "Automatically hide the taskbar" and "Show my taskbar on all displays".
#   2. Settings > System > Display: arrange the displays (stacked, side by
#      side, offset) and give them different scaling.
#   3. Disable the mod in Windhawk. The first line of output says whether it
#      is still loaded in Explorer.
#   4. Run with -Watch 30, let every taskbar hide, then reveal each one once.
#
# All coordinates are physical pixels of the virtual desktop.

param(
    [int]$Watch = 0,
    [int]$IntervalMs = 50,
    [string]$Out = "",
    [string]$Class = ""
)

# The C# is in tools/taskbar-native.cs and tools/measure-taskbars.cs.
. (Join-Path $PSScriptRoot 'taskbar-common.ps1')
Import-TaskbarTypes

function Format-Rect($o) { "({0},{1},{2},{3}) {4}x{5}" -f $o.Left, $o.Top, $o.Right, $o.Bottom, ($o.Right - $o.Left), ($o.Bottom - $o.Top) }

function Format-Taskbar($t) {
    $state = if (-not $t.Visible) { "not visible" } elseif ($t.Cloaked) { "cloaked" } else { "visible" }
    "{0,-22} hwnd 0x{1:X}  {2}  dpi {3} ({4}%)  {5}  mostly on {6}  [{7}]" -f `
        $t.Class, $t.Hwnd, (Format-Rect $t), $t.Dpi, [int]($t.Dpi * 100 / 96), $state, $t.MostlyOn, $t.Split
}

function Get-Context {
    $adv = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -ErrorAction SilentlyContinue
    [ordered]@{
        time        = (Get-Date).ToString('o')
        taskbarDll  = Taskbar-DllVersion
        modLoaded   = Mod-Loaded
        allDisplays = [int]$adv.MMTaskbarEnabled
        alignment   = [int]$adv.TaskbarAl
    }
}

$ctx = Get-Context
$first = [TaskbarMeasure]::Take($Class)

"taskbar.dll {0}   mod loaded in Explorer: {1}   auto-hide: {2}   taskbar on all displays: {3}" -f `
    $ctx.taskbarDll, $ctx.modLoaded, $first.AutoHide, ($ctx.allDisplays -eq 1)
"Windows reports the taskbar on edge {0} (0 left, 1 top, 2 right, 3 bottom) at ({1},{2},{3},{4})" -f `
    $first.ReportedEdge, $first.ReportedLeft, $first.ReportedTop, $first.ReportedRight, $first.ReportedBottom
""
"Monitors:"
foreach ($m in $first.Monitors) {
    "  {0,-10} {1}  dpi {2} ({3}%){4}" -f $m.Device, (Format-Rect $m), $m.Dpi, [int]($m.Dpi * 100 / 96), $(if ($m.Primary) { "  primary" } else { "" })
}
""
$(if ($Class) { "Taskbars and $Class windows:" } else { "Taskbars:" })
foreach ($t in $first.Taskbars) { "  " + (Format-Taskbar $t) }
if (-not $first.Taskbars) { "  (none found)" }

function Write-Record($record) {
    if ($Out) { ($record | ConvertTo-Json -Depth 6 -Compress) | Add-Content -Path $Out -Encoding UTF8 }
}
Write-Record ([ordered]@{ kind = 'snapshot'; context = $ctx; monitors = $first.Monitors; taskbars = $first.Taskbars
                          cursor = @($first.CursorX, $first.CursorY); autoHide = $first.AutoHide })

if ($Watch -le 0) { return }

""
"Watching for $Watch s. Let each taskbar hide, then reveal it. A line appears on every change."
$last = @{}
foreach ($t in $first.Taskbars) { $last[$t.Hwnd] = Format-Taskbar $t }
$start = [Diagnostics.Stopwatch]::StartNew()
while ($start.Elapsed.TotalSeconds -lt $Watch) {
    Start-Sleep -Milliseconds $IntervalMs
    $s = [TaskbarMeasure]::Take($Class)
    foreach ($t in $s.Taskbars) {
        $line = Format-Taskbar $t
        if ($last[$t.Hwnd] -ne $line) {
            $last[$t.Hwnd] = $line
            "{0,7:N2}s  cursor ({1},{2})  {3}" -f $start.Elapsed.TotalSeconds, $s.CursorX, $s.CursorY, $line
            Write-Record ([ordered]@{ kind = 'change'; t = [math]::Round($start.Elapsed.TotalSeconds, 3)
                                      cursor = @($s.CursorX, $s.CursorY); taskbar = $t })
        }
    }
}
"Done."
