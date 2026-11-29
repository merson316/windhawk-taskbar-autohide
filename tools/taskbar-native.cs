// What tools/test-taskbars.ps1 and tools/measure-taskbars.ps1 both read from
// Windows: the displays, the taskbar windows, and what the shell reports about
// the taskbar. Each script's own class derives from this one, so the names
// below are in scope there unqualified. Loaded by Import-TaskbarTypes in
// tools/taskbar-common.ps1. C# 5: Windows PowerShell 5.1 compiles it too.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public class TaskbarNative {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    public struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct MONITORINFOEX {
        public int cbSize; public RECT rcMonitor; public RECT rcWork; public uint dwFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string szDevice;
    }
    [StructLayout(LayoutKind.Sequential)]
    public struct APPBARDATA {
        public int cbSize; public IntPtr hWnd; public uint uCallbackMessage; public uint uEdge;
        public RECT rc; public IntPtr lParam;
    }
    public delegate bool MonitorEnumProc(IntPtr hMonitor, IntPtr hdc, IntPtr rect, IntPtr data);

    [DllImport("user32.dll")] protected static extern IntPtr SetThreadDpiAwarenessContext(IntPtr ctx);
    [DllImport("user32.dll")] protected static extern bool EnumDisplayMonitors(IntPtr hdc, IntPtr clip, MonitorEnumProc proc, IntPtr data);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] protected static extern bool GetMonitorInfoW(IntPtr hMonitor, ref MONITORINFOEX info);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] protected static extern IntPtr FindWindowExW(IntPtr parent, IntPtr after, string cls, string title);
    [DllImport("user32.dll")] protected static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] protected static extern uint GetDpiForWindow(IntPtr hWnd);
    [DllImport("user32.dll")] protected static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] protected static extern bool GetCursorPos(out POINT p);
    [DllImport("shcore.dll")] protected static extern int GetDpiForMonitor(IntPtr hMonitor, int type, out uint x, out uint y);
    [DllImport("dwmapi.dll")] protected static extern int DwmGetWindowAttribute(IntPtr hWnd, int attr, out int value, int size);
    [DllImport("shell32.dll")] protected static extern UIntPtr SHAppBarMessage(uint msg, ref APPBARDATA data);

    public class Monitor {
        public string Device; public bool Primary; public uint Dpi;
        public int Left, Top, Right, Bottom;
    }

    // The two taskbar window classes, primary first.
    protected static readonly string[] TaskbarClasses = { "Shell_TrayWnd", "Shell_SecondaryTrayWnd" };

    // Per-monitor aware v2 for this thread, so every rectangle is in physical
    // pixels whatever the PowerShell host declares. Unaware puts it back.
    protected static IntPtr Aware() { return SetThreadDpiAwarenessContext(new IntPtr(-4)); }
    protected static void Unaware(IntPtr old) { SetThreadDpiAwarenessContext(old); }

    public static List<Monitor> Monitors() {
        IntPtr old = Aware();
        try {
            List<Monitor> list = new List<Monitor>();
            EnumDisplayMonitors(IntPtr.Zero, IntPtr.Zero, delegate(IntPtr h, IntPtr hdc, IntPtr r, IntPtr d) {
                MONITORINFOEX mi = new MONITORINFOEX();
                mi.cbSize = Marshal.SizeOf(typeof(MONITORINFOEX));
                if (GetMonitorInfoW(h, ref mi)) {
                    Monitor m = new Monitor();
                    m.Device = mi.szDevice.Replace("\\\\.\\", "");
                    m.Primary = (mi.dwFlags & 1) != 0;
                    m.Left = mi.rcMonitor.Left; m.Top = mi.rcMonitor.Top;
                    m.Right = mi.rcMonitor.Right; m.Bottom = mi.rcMonitor.Bottom;
                    uint x, y;
                    m.Dpi = GetDpiForMonitor(h, 0, out x, out y) == 0 ? x : 0;   // MDT_EFFECTIVE_DPI
                    list.Add(m);
                }
                return true;
            }, IntPtr.Zero);
            return list;
        } finally { Unaware(old); }
    }

    // What Windows reports as the taskbar's edge and rectangle.
    protected static APPBARDATA TaskbarPos() {
        APPBARDATA pos = new APPBARDATA();
        pos.cbSize = Marshal.SizeOf(typeof(APPBARDATA));
        SHAppBarMessage(5, ref pos);                    // ABM_GETTASKBARPOS
        return pos;
    }
    public static uint Edge() { return TaskbarPos().uEdge; }
    public static bool AutoHide() {
        APPBARDATA abd = new APPBARDATA();
        abd.cbSize = Marshal.SizeOf(typeof(APPBARDATA));
        return (SHAppBarMessage(4, ref abd).ToUInt64() & 1) != 0;   // ABM_GETSTATE, ABS_AUTOHIDE
    }

    protected static bool Cloaked(IntPtr h) {
        int cloaked = 0;
        DwmGetWindowAttribute(h, 14, out cloaked, 4);   // DWMWA_CLOAKED
        return cloaked != 0;
    }

    // Every top-level window of the class, with the given title if not null.
    protected static List<IntPtr> TopLevel(string cls, string title) {
        List<IntPtr> list = new List<IntPtr>();
        IntPtr w = IntPtr.Zero;
        while ((w = FindWindowExW(IntPtr.Zero, w, cls, title)) != IntPtr.Zero) list.Add(w);
        return list;
    }
}
