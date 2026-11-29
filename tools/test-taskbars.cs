// The native half of tools/test-taskbars.ps1: reads the taskbars, looks at
// the screen, and drives the pointer and keyboard. Builds on
// tools/taskbar-native.cs.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

public class TaskbarDriver : TaskbarNative {
    [StructLayout(LayoutKind.Sequential)]
    struct MOUSEINPUT { public int dx, dy, mouseData, dwFlags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Sequential)]
    struct KEYBDINPUT { public ushort wVk, wScan; public uint dwFlags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Explicit, Size = 40)]
    struct INPUT {
        [FieldOffset(0)] public int type;
        [FieldOffset(8)] public MOUSEINPUT mi;
        [FieldOffset(8)] public KEYBDINPUT ki;
    }
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowTextW(IntPtr hWnd, StringBuilder text, int max);
    [DllImport("user32.dll")] static extern int GetWindowRgnBox(IntPtr hWnd, out RECT box);
    [DllImport("user32.dll")] static extern int GetWindowLongW(IntPtr hWnd, int index);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern uint SendInput(uint count, INPUT[] inputs, int size);
    [DllImport("user32.dll")] static extern IntPtr SendMessageTimeoutW(IntPtr hWnd, uint msg, IntPtr w, IntPtr l, uint flags, uint ms, out IntPtr result);
    [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint flags);
    [DllImport("user32.dll")] static extern IntPtr OpenInputDesktop(uint flags, bool inherit, uint access);
    [DllImport("user32.dll")] static extern bool CloseDesktop(IntPtr h);
    // Keeps the display on while the run lasts, as a video player does. It
    // is a request by this process, gone when it ends; no setting changes.
    public static void StayAwake(bool on) {
        SetThreadExecutionState(on ? 0x80000003u : 0x80000000u);   // ES_CONTINUOUS | SYSTEM | DISPLAY
    }
    // Whether the desktop can be seen and driven: not while the PC is locked.
    public static bool DesktopThere() {
        IntPtr d = OpenInputDesktop(0, false, 0x0100);   // DESKTOP_SWITCHDESKTOP
        if (d == IntPtr.Zero) return false;
        CloseDesktop(d);
        return true;
    }
    [DllImport("winmm.dll")] static extern uint timeBeginPeriod(uint ms);
    [DllImport("winmm.dll")] static extern uint timeEndPeriod(uint ms);

    public class Bar {
        public string Name; public string Class; public long Hwnd; public bool Primary;
        public int Left, Top, Right, Bottom;          // the window
        public int Thickness;
        public string Home;                           // its display, "" if on no display's edge
        public uint Dpi; public uint HomeDpi;
        public int Showing;                           // thickness in view on its own display
        public long Spill;                            // pixels in view on other displays
        public int ContentDx, ContentDy;              // content window against the taskbar window
        public bool ContentFills; public bool ContentVisible;
        public bool Topmost; public bool Visible; public bool Cloaked;
        public string Region;                         // "" none, else its box in window coordinates
    }
    public class Panel {
        public string Class; public string Title; public long Hwnd;
        public int Left, Top, Right, Bottom; public bool Showing; public string Inside;
    }
    public class Sample {
        public double Ms; public int Showing; public long Spill; public int ContentDx, ContentDy;
        public uint Dpi; public bool ContentVisible;
        public int Drawn;                             // thickness drawn on screen, -1 if not looked at
    }

    static RECT Cut(RECT a, int l, int t, int r, int b) {
        RECT o = new RECT();
        o.Left = Math.Max(a.Left, l); o.Top = Math.Max(a.Top, t);
        o.Right = Math.Min(a.Right, r); o.Bottom = Math.Min(a.Bottom, b);
        if (o.Right < o.Left) o.Right = o.Left;
        if (o.Bottom < o.Top) o.Bottom = o.Top;
        return o;
    }
    static long Area(RECT a) { return (long)(a.Right - a.Left) * (a.Bottom - a.Top); }

    // The display a taskbar belongs to: the one whose edge it lies along,
    // shown or hidden, wherever most of the window happens to be.
    static Monitor HomeOf(RECT w, int th, uint edge, List<Monitor> mons) {
        foreach (Monitor m in mons) {
            bool at; long along; long span;
            if (edge == 3)      at = w.Top >= m.Bottom - th - 2 && w.Top <= m.Bottom + 2;
            else if (edge == 1) at = w.Bottom >= m.Top - 2 && w.Bottom <= m.Top + th + 2;
            else if (edge == 0) at = w.Right >= m.Left - 2 && w.Right <= m.Left + th + 2;
            else                at = w.Left >= m.Right - th - 2 && w.Left <= m.Right + 2;
            if (edge == 1 || edge == 3) {
                along = Math.Min(w.Right, m.Right) - Math.Max(w.Left, m.Left);
                span = Math.Min(w.Right - w.Left, m.Right - m.Left);
            } else {
                along = Math.Min(w.Bottom, m.Bottom) - Math.Max(w.Top, m.Top);
                span = Math.Min(w.Bottom - w.Top, m.Bottom - m.Top);
            }
            if (at && along * 2 > span) return m;
        }
        return null;
    }

    static Bar Measure(IntPtr h, string cls, uint edge, List<Monitor> mons) {
        Bar b = new Bar();
        RECT w; GetWindowRect(h, out w);
        b.Class = cls; b.Hwnd = h.ToInt64(); b.Primary = cls == "Shell_TrayWnd";
        b.Left = w.Left; b.Top = w.Top; b.Right = w.Right; b.Bottom = w.Bottom;
        b.Thickness = Math.Min(w.Right - w.Left, w.Bottom - w.Top);
        b.Dpi = GetDpiForWindow(h);
        b.Visible = IsWindowVisible(h);
        b.Cloaked = Cloaked(h);
        b.Topmost = (GetWindowLongW(h, -20) & 8) != 0;  // GWL_EXSTYLE, WS_EX_TOPMOST

        // What can be in view: the window, less whatever its region cuts off.
        RECT seen = w;
        RECT box;
        int kind = GetWindowRgnBox(h, out box);         // 0 none, 1 empty
        b.Region = kind == 0 ? "" : kind == 1 ? "empty" : box.Left + "," + box.Top + "," + box.Right + "," + box.Bottom;
        if (kind == 1) seen = Cut(w, 0, 0, 0, 0);
        else if (kind > 1) seen = Cut(w, w.Left + box.Left, w.Top + box.Top, w.Left + box.Right, w.Top + box.Bottom);
        if (!b.Visible || b.Cloaked) seen = Cut(w, 0, 0, 0, 0);

        Monitor home = HomeOf(w, b.Thickness, edge, mons);
        b.Home = home == null ? "" : home.Device;
        b.HomeDpi = home == null ? 0 : home.Dpi;
        foreach (Monitor m in mons) {
            RECT part = Cut(seen, m.Left, m.Top, m.Right, m.Bottom);
            if (m == home) b.Showing = (edge == 0 || edge == 2) ? part.Right - part.Left : part.Bottom - part.Top;
            else b.Spill += Area(part);
        }

        IntPtr content = FindWindowExW(h, IntPtr.Zero, "Windows.UI.Composition.DesktopWindowContentBridge", null);
        if (content != IntPtr.Zero) {
            RECT c; GetWindowRect(content, out c);
            b.ContentDx = c.Left - w.Left; b.ContentDy = c.Top - w.Top;
            b.ContentFills = c.Left == w.Left && c.Top == w.Top && c.Right == w.Right && c.Bottom == w.Bottom;
            b.ContentVisible = IsWindowVisible(content);
        }
        b.Name = b.Primary ? "primary" : "secondary@" + (b.Home == "" ? "?" : b.Home);
        return b;
    }

    public static List<Bar> Bars() {
        IntPtr old = Aware();
        try {
            List<Monitor> mons = Monitors();
            uint edge = Edge();
            List<Bar> list = new List<Bar>();
            foreach (string cls in TaskbarClasses)
                foreach (IntPtr w in TopLevel(cls, null))
                    list.Add(Measure(w, cls, edge, mons));
            return list;
        } finally { Unaware(old); }
    }

    // ---- what is on screen
    // A strip of the display where a taskbar shows: 300 px of its length at
    // the middle, its whole thickness. Compared with the same strip taken
    // while the taskbar was hidden, line by line across the thickness, it
    // says how much of the taskbar is drawn, whatever the windows claim.
    // Its bitmap, drawing surface and pixel buffer are made once, in
    // Remember, and used again for every look (about one a millisecond).
    class Strip : IDisposable {
        public int X, Y, W, H; public bool Vertical;
        public int[] Hidden;                          // the strip with the taskbar hidden
        public int[] Now;                             // the last look
        public Bitmap Bmp; public Graphics G;
        public void Dispose() { G.Dispose(); Bmp.Dispose(); }
    }
    static Dictionary<long, Strip> strips = new Dictionary<long, Strip>();

    // Copies the strip from the screen into st.Now.
    static void Grab(Strip st) {
        st.G.CopyFromScreen(st.X, st.Y, 0, 0, new Size(st.W, st.H), CopyPixelOperation.SourceCopy);
        BitmapData d = st.Bmp.LockBits(new Rectangle(0, 0, st.W, st.H), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
        try { Marshal.Copy(d.Scan0, st.Now, 0, st.Now.Length); }
        finally { st.Bmp.UnlockBits(d); }
    }

    // Call while the taskbar is hidden: remembers what its display shows then.
    // `home` is the taskbar's display, `thickness` its window's.
    public static bool Remember(long hwnd, uint edge, Monitor home, int thickness) {
        if (home == null) return false;
        IntPtr old = Aware();
        try {
            Monitor m = home;
            int th = thickness;
            Strip st = new Strip();
            st.Vertical = edge == 0 || edge == 2;
            if (st.Vertical) {
                st.W = th; st.H = Math.Min(300, m.Bottom - m.Top);
                st.X = edge == 0 ? m.Left : m.Right - th;
                st.Y = (m.Top + m.Bottom) / 2 - st.H / 2;
            } else {
                st.H = th; st.W = Math.Min(300, m.Right - m.Left);
                st.Y = edge == 1 ? m.Top : m.Bottom - th;
                st.X = (m.Left + m.Right) / 2 - st.W / 2;
            }
            st.Bmp = new Bitmap(st.W, st.H, PixelFormat.Format32bppArgb);
            st.G = Graphics.FromImage(st.Bmp);
            st.Now = new int[st.W * st.H];
            Grab(st);
            st.Hidden = (int[])st.Now.Clone();
            Strip before;
            if (strips.TryGetValue(hwnd, out before)) before.Dispose();
            strips[hwnd] = st;
            return true;
        } finally { Unaware(old); }
    }

    static int Drawn(long hwnd) {
        Strip st;
        if (!strips.TryGetValue(hwnd, out st)) return -1;
        Grab(st);
        int[] now = st.Now;
        int lines = st.Vertical ? st.W : st.H;
        int across = st.Vertical ? st.H : st.W;
        int drawn = 0;
        for (int line = 0; line < lines; line++) {
            int differ = 0;
            for (int k = 0; k < across; k++) {
                int i = st.Vertical ? k * st.W + line : line * st.W + k;
                int a = now[i], b = st.Hidden[i];
                int d = Math.Abs(((a >> 16) & 255) - ((b >> 16) & 255)) + Math.Abs(((a >> 8) & 255) - ((b >> 8) & 255)) + Math.Abs((a & 255) - (b & 255));
                if (d > 24) differ++;
            }
            if (differ * 12 > across) drawn++;
        }
        return drawn;
    }

    // Watches one taskbar and records every change, until it has shown
    // `target` thickness for `stableMs`, or `maxMs` has passed.
    public static List<Sample> Trace(long hwnd, int target, int tolerance, int stableMs, int maxMs) {
        IntPtr old = Aware();
        try {
            List<Monitor> mons = Monitors();
            uint edge = Edge();
            IntPtr h = new IntPtr(hwnd);
            List<Sample> list = new List<Sample>();
            Stopwatch sw = Stopwatch.StartNew();
            double reached = -1;
            timeBeginPeriod(1);     // or Sleep(1) lasts 15 ms and steps are missed
            try {
            while (sw.Elapsed.TotalMilliseconds < maxMs) {
                Bar b = Measure(h, "", edge, mons);
                int drawn = Drawn(hwnd);
                double now = sw.Elapsed.TotalMilliseconds;
                Sample last = list.Count > 0 ? list[list.Count - 1] : null;
                if (last == null || last.Showing != b.Showing || last.Spill != b.Spill ||
                    last.ContentDx != b.ContentDx || last.ContentDy != b.ContentDy ||
                    last.Dpi != b.Dpi || last.ContentVisible != b.ContentVisible || last.Drawn != drawn) {
                    Sample s = new Sample();
                    s.Ms = now; s.Showing = b.Showing; s.Spill = b.Spill;
                    s.ContentDx = b.ContentDx; s.ContentDy = b.ContentDy;
                    s.Dpi = b.Dpi; s.ContentVisible = b.ContentVisible; s.Drawn = drawn;
                    list.Add(s);
                }
                if (Math.Abs(b.Showing - target) <= tolerance) {
                    if (reached < 0) reached = now;
                    if (now - reached >= stableMs) break;
                } else reached = -1;
                Thread.Sleep(1);
            }
            } finally { timeEndPeriod(1); }
            return list;
        } finally { Unaware(old); }
    }

    static int lastX = int.MinValue, lastY = int.MinValue;

    public static void MoveTo(int x, int y) {
        IntPtr old = Aware();
        try {
            // One pixel short, then a real one-pixel move, so that Windows
            // sees mouse input and not only a new position.
            SetCursorPos(x - 1, y);
            INPUT[] inp = new INPUT[1];
            inp[0].type = 0; inp[0].mi.dx = 1; inp[0].mi.dwFlags = 1;   // MOUSEEVENTF_MOVE
            SendInput(1, inp, Marshal.SizeOf(typeof(INPUT)));
            Thread.Sleep(20);
            SetCursorPos(x, y);
            lastX = x; lastY = y;
        } finally { Unaware(old); }
    }
    public static int[] Pointer() {
        IntPtr old = Aware();
        try { POINT p; GetCursorPos(out p); return new int[] { p.X, p.Y }; }
        finally { Unaware(old); }
    }
    // The owner has taken the mouse back.
    public static bool PointerTaken() {
        if (lastX == int.MinValue) return false;
        int[] p = Pointer();
        return Math.Abs(p[0] - lastX) > 60 || Math.Abs(p[1] - lastY) > 60;
    }

    public static void Keys(ushort[] vks) {
        INPUT[] inp = new INPUT[vks.Length * 2];
        for (int i = 0; i < vks.Length; i++) {
            inp[i].type = 1; inp[i].ki.wVk = vks[i];
            int up = vks.Length * 2 - 1 - i;
            inp[up].type = 1; inp[up].ki.wVk = vks[i]; inp[up].ki.dwFlags = 2;   // KEYEVENTF_KEYUP
        }
        SendInput((uint)inp.Length, inp, Marshal.SizeOf(typeof(INPUT)));
    }

    // What Settings sends when the taskbar's position is changed: the tray's
    // private setting message, setting 6, value = the edge.
    public static bool SetEdge(uint edge) {
        IntPtr tray = FindWindowExW(IntPtr.Zero, IntPtr.Zero, "Shell_TrayWnd", null);
        if (tray == IntPtr.Zero) return false;
        IntPtr res;
        return SendMessageTimeoutW(tray, 0x5CA, new IntPtr(6), new IntPtr(edge), 2, 5000, out res) != IntPtr.Zero;
    }

    public static List<Panel> Panels(string cls, string title) {
        IntPtr old = Aware();
        try {
            List<Monitor> mons = Monitors();
            List<Panel> list = new List<Panel>();
            foreach (IntPtr w in TopLevel(cls, title)) {
                Panel p = new Panel();
                RECT r; GetWindowRect(w, out r);
                StringBuilder sb = new StringBuilder(128); GetWindowTextW(w, sb, 128);
                p.Class = cls; p.Title = sb.ToString(); p.Hwnd = w.ToInt64();
                p.Left = r.Left; p.Top = r.Top; p.Right = r.Right; p.Bottom = r.Bottom;
                p.Showing = IsWindowVisible(w) && !Cloaked(w) && Area(r) > 0;
                p.Inside = "";
                foreach (Monitor m in mons)
                    if (r.Left >= m.Left && r.Top >= m.Top && r.Right <= m.Right && r.Bottom <= m.Bottom) p.Inside = m.Device;
                list.Add(p);
            }
            return list;
        } finally { Unaware(old); }
    }
}
