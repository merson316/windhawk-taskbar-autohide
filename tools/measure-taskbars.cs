// The native half of tools/measure-taskbars.ps1: one snapshot of every
// taskbar's rectangle, DPI and visibility. Builds on tools/taskbar-native.cs.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public class TaskbarMeasure : TaskbarNative {
    public class Taskbar {
        public string Class; public long Hwnd; public uint Dpi; public bool Visible; public bool Cloaked;
        public int Left, Top, Right, Bottom;
        // Pixels of the window on each monitor, as "device=count" in monitor order.
        public string Split; public string MostlyOn;
    }
    public class Snapshot {
        public List<Monitor> Monitors = new List<Monitor>();
        public List<Taskbar> Taskbars = new List<Taskbar>();
        public int CursorX, CursorY; public bool AutoHide;
        // What Windows reports as the taskbar's edge and rectangle (ABM_GETTASKBARPOS).
        public uint ReportedEdge; public int ReportedLeft, ReportedTop, ReportedRight, ReportedBottom;
    }

    static long Overlap(RECT a, Monitor m) {
        long w = Math.Min(a.Right, m.Right) - Math.Max(a.Left, m.Left);
        long h = Math.Min(a.Bottom, m.Bottom) - Math.Max(a.Top, m.Top);
        return (w > 0 && h > 0) ? w * h : 0;
    }

    public static Snapshot Take() { return Take(null); }

    public static Snapshot Take(string extraClass) {
        IntPtr old = Aware();
        try {
            Snapshot s = new Snapshot();
            s.Monitors = Monitors();

            List<string> classes = new List<string>(TaskbarClasses);
            if (!String.IsNullOrEmpty(extraClass)) classes.Add(extraClass);
            foreach (string cls in classes) {
                foreach (IntPtr w in TopLevel(cls, null)) {
                    Taskbar t = new Taskbar();
                    RECT r; GetWindowRect(w, out r);
                    t.Class = cls; t.Hwnd = w.ToInt64(); t.Dpi = GetDpiForWindow(w);
                    t.Visible = IsWindowVisible(w);
                    t.Cloaked = Cloaked(w);
                    t.Left = r.Left; t.Top = r.Top; t.Right = r.Right; t.Bottom = r.Bottom;
                    StringBuilder split = new StringBuilder();
                    long best = 0;
                    t.MostlyOn = "(no monitor)";
                    foreach (Monitor m in s.Monitors) {
                        long px = Overlap(r, m);
                        if (px == 0) continue;
                        if (split.Length > 0) split.Append(' ');
                        split.Append(m.Device).Append('=').Append(px);
                        if (px > best) { best = px; t.MostlyOn = m.Device; }
                    }
                    t.Split = split.ToString();
                    s.Taskbars.Add(t);
                }
            }

            POINT p; GetCursorPos(out p);
            s.CursorX = p.X; s.CursorY = p.Y;
            s.AutoHide = AutoHide();
            APPBARDATA pos = TaskbarPos();
            s.ReportedEdge = pos.uEdge;
            s.ReportedLeft = pos.rc.Left; s.ReportedTop = pos.rc.Top;
            s.ReportedRight = pos.rc.Right; s.ReportedBottom = pos.rc.Bottom;
            return s;
        } finally { Unaware(old); }
    }
}
