"""The mod's pure logic: the block between // ==PureLogic== and
// ==/PureLogic==, compiled on its own with Windhawk's compiler and driven
through a small command line. Each command takes integers and prints
integers, so a test reads as inputs and expected outputs."""
import re
import subprocess

import pytest

from windhawk_compiler import SRC, compile_harness

HARNESS = r'''
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
%s

int main(int argc, char** argv) {
    if (argc < 2) return 2;
    const char* cmd = argv[1];
    long long a[64] = {};
    int n = 0;
    for (int i = 2; i < argc && n < 64; i++) a[n++] = atoll(argv[i]);
    (void)a;
    if (!strcmp(cmd, "answer")) {
        printf("42\n");
        return 0;
    }
    if (!strcmp(cmd, "burst")) {   // holdMs gapMs (now request pointer surface)...
        BurstState state{0, 0, -1};
        for (int i = 2; i + 3 < n; i += 4) {
            printf("%%d\n", (int)BurstDecide(&state, a[i], (int)a[i + 1], (int)a[0], (int)a[1],
                                             a[i + 2] != 0, a[i + 3] != 0));
        }
        return 0;
    }
    if (!strcmp(cmd, "delay")) {   // now lastKeptUp delayMs
        printf("%%d\n", HideDelayElapsed(a[0], a[1], (int)a[2]) ? 1 : 0);
        return 0;
    }
    if (!strcmp(cmd, "beyond")) {   // own(4) edge others(4 each)
        RECT own{(LONG)a[0], (LONG)a[1], (LONG)a[2], (LONG)a[3]};
        RECT others[8];
        int count = 0;
        for (int i = 5; i + 3 < n && count < 8; i += 4) {
            others[count++] = {(LONG)a[i], (LONG)a[i + 1], (LONG)a[i + 2], (LONG)a[i + 3]};
        }
        printf("%%d\n", DisplayBeyond(own, (UINT)a[4], others, count) ? 1 : 0);
        return 0;
    }
    if (!strcmp(cmd, "facing")) {   // own(4) others(4 each) -> mask
        RECT own{(LONG)a[0], (LONG)a[1], (LONG)a[2], (LONG)a[3]};
        RECT others[8];
        int count = 0;
        for (int i = 4; i + 3 < n && count < 8; i += 4) {
            others[count++] = {(LONG)a[i], (LONG)a[i + 1], (LONG)a[i + 2], (LONG)a[i + 3]};
        }
        printf("%%ld\n", FacingMask(own, others, count));
        return 0;
    }
    if (!strcmp(cmd, "near")) {   // own(4) edge thickness others(4 each)
        RECT own{(LONG)a[0], (LONG)a[1], (LONG)a[2], (LONG)a[3]};
        RECT others[8];
        int count = 0;
        for (int i = 6; i + 3 < n && count < 8; i += 4) {
            others[count++] = {(LONG)a[i], (LONG)a[i + 1], (LONG)a[i + 2], (LONG)a[i + 3]};
        }
        printf("%%d\n", HiddenNearOther(own, (UINT)a[4], (int)a[5], others, count) ? 1 : 0);
        return 0;
    }
    if (!strcmp(cmd, "place")) {   // shownX shownY width height edge held hiddenPx
        BarPlacement p = PlaceBar({(LONG)a[0], (LONG)a[1]}, {(LONG)a[2], (LONG)a[3]}, (UINT)a[4],
                                  a[5] != 0, (int)a[6]);
        printf("%%d %%d %%ld %%ld %%ld %%ld %%d %%d %%d\n", p.x, p.y, p.region.left, p.region.top,
               p.region.right, p.region.bottom, p.clipped ? 1 : 0, p.contentDx, p.contentDy);
        return 0;
    }
    if (!strcmp(cmd, "thickness")) {   // width height edge
        printf("%%d\n", Thickness({(LONG)a[0], (LONG)a[1]}, (UINT)a[2]));
        return 0;
    }
    if (!strcmp(cmd, "offset")) {   // display(4) bar(4) -> dx dy hiddenPx
        POINT d = HiddenOffset({(LONG)a[0], (LONG)a[1], (LONG)a[2], (LONG)a[3]},
                               {(LONG)a[4], (LONG)a[5], (LONG)a[6], (LONG)a[7]});
        printf("%%ld %%ld %%d\n", d.x, d.y, HiddenPx(d));
        return 0;
    }
    if (!strcmp(cmd, "band")) {   // own(4) edge depth
        RECT b = BandPast({(LONG)a[0], (LONG)a[1], (LONG)a[2], (LONG)a[3]}, (UINT)a[4], (int)a[5]);
        printf("%%ld %%ld %%ld %%ld\n", b.left, b.top, b.right, b.bottom);
        return 0;
    }
    if (!strcmp(cmd, "strip")) {   // display(4) bar(4) edge widthPx dpi
        RECT r = RevealStrip({(LONG)a[0], (LONG)a[1], (LONG)a[2], (LONG)a[3]},
                             {(LONG)a[4], (LONG)a[5], (LONG)a[6], (LONG)a[7]}, (UINT)a[8], (int)a[9],
                             (UINT)a[10]);
        printf("%%ld %%ld %%ld %%ld\n", r.left, r.top, r.right, r.bottom);
        return 0;
    }
    if (!strcmp(cmd, "dwell")) {
        printf("%%d\n", HeldDwellMs((int)a[0]));
        return 0;
    }
    if (!strcmp(cmd, "fps")) {   // displayHz capFps
        printf("%%d\n", StepsPerSecond((int)a[0], (int)a[1]));
        return 0;
    }
    if (!strcmp(cmd, "panel")) {   // visible cloaked onDisplay
        printf("%%d\n", PanelCountsAsOpen(a[0] != 0, a[1] != 0, a[2] != 0) ? 1 : 0);
        return 0;
    }
    if (!strcmp(cmd, "diff")) {   // nHave have... nSeen seen...
        HWND have[16], seen[16], add[16], drop[16];
        int nHave = (int)a[0], nSeen = (int)a[1 + nHave], nDrop = 0;
        for (int i = 0; i < nHave; i++) have[i] = (HWND)(INT_PTR)a[1 + i];
        for (int i = 0; i < nSeen; i++) seen[i] = (HWND)(INT_PTR)a[2 + nHave + i];
        int nAdd = DiffWindows(have, nHave, seen, nSeen, add, drop, &nDrop);
        printf("%%d", nAdd);
        for (int i = 0; i < nAdd; i++) printf(" %%lld", (long long)(INT_PTR)add[i]);
        printf(" %%d", nDrop);
        for (int i = 0; i < nDrop; i++) printf(" %%lld", (long long)(INT_PTR)drop[i]);
        printf("\n");
        return 0;
    }
    if (!strcmp(cmd, "belongs")) {   // display(4) bar(4) edge
        printf("%%d\n", BarBelongsTo({(LONG)a[0], (LONG)a[1], (LONG)a[2], (LONG)a[3]},
                                     {(LONG)a[4], (LONG)a[5], (LONG)a[6], (LONG)a[7]},
                                     (UINT)a[8]) ? 1 : 0);
        return 0;
    }
    if (!strcmp(cmd, "heldstrip")) {
        printf("%%d\n", HeldStripPx((int)a[0]));
        return 0;
    }
    if (!strcmp(cmd, "offwarn")) {   // offSince now waitMs
        printf("%%d\n", AutoHideOffLongEnough(a[0], a[1], (int)a[2]) ? 1 : 0);
        return 0;
    }
    if (!strcmp(cmd, "target")) {   // thickness hideFully held
        printf("%%d\n", HiddenTarget((int)a[0], a[1] != 0, a[2] != 0));
        return 0;
    }
    if (!strcmp(cmd, "vetooff")) {   // lastUnhide holdUntil request now gapMs
        BurstState state{a[0], a[1], (int)a[2]};
        printf("%%d\n", BurstOverridesVeto(&state, a[3], (int)a[4]) ? 1 : 0);
        return 0;
    }
    fprintf(stderr, "unknown command %%s\n", cmd);
    return 3;
}
'''


def extract_logic(src):
    m = re.search(r'(?ms)^// ==PureLogic==\n(.*?)^// ==/PureLogic==', src)
    assert m, 'PureLogic block not found in the mod'
    return m.group(1)


def build_logic(tmp_path):
    exe, _ = compile_harness(tmp_path, HARNESS % extract_logic(open(SRC).read()))

    def run(command, *args):
        p = subprocess.run([str(exe), command, *(str(int(a)) for a in args)], capture_output=True, text=True)
        assert p.returncode == 0, p.stderr or f'exit {p.returncode}'
        return [int(v) for v in p.stdout.split()]
    return run


@pytest.fixture(scope='module')
def logic(tmp_path_factory):
    return build_logic(tmp_path_factory.mktemp('logic'))


def test_block_is_found_and_compiles(logic):
    assert logic('answer') == [42]


# ---- notification bursts (#9) ------------------------------------------------
# Events are (now ms, request, pointer at the edge, shell surface in front).
# Verdicts: 0 begin a burst and show, 1 let Windows show it, 2 keep hidden.

HOLD, GAP = 1500, 10000


def burst(logic, *events):
    return logic('burst', HOLD, GAP, *[v for e in events for v in e])


def test_repeat_flashes_show_once(logic):
    # Request 17 every 5.6 s: shown once, then kept hidden.
    assert burst(logic, (0, 17, 0, 0), (5600, 17, 0, 0), (11200, 17, 0, 0)) == [0, 2, 2]


def test_stray_request_passes_without_starting_a_burst(logic):
    # A 15 between the 17s is shown, and the next 17 is still a repeat.
    assert burst(logic, (0, 17, 0, 0), (3000, 15, 0, 0), (5600, 17, 0, 0)) == [0, 1, 2]


def test_repeat_inside_its_hold_passes(logic):
    assert burst(logic, (0, 17, 0, 0), (1000, 17, 0, 0)) == [0, 1]


def test_quiet_longer_than_the_gap_begins_again(logic):
    assert burst(logic, (0, 17, 0, 0), (10001, 17, 0, 0)) == [0, 0]


def test_pointer_or_open_surface_lets_a_repeat_through(logic):
    assert burst(logic, (0, 17, 0, 0), (5600, 17, 1, 0)) == [0, 1]
    assert burst(logic, (0, 17, 0, 0), (5600, 17, 0, 1)) == [0, 1]


# ---- hide delay (#12) --------------------------------------------------------

def test_hide_delay(logic):
    # now, last moment something kept the taskbar up, delay
    assert logic('delay', 1000, 1000, 0) == [1]      # 0 hides at once
    assert logic('delay', 1499, 1000, 500) == [0]
    assert logic('delay', 1500, 1000, 500) == [1]


# ---- geometry: taskbars held on their own display (#11) ----------------------
# Edges: 0 left, 1 top, 2 right, 3 bottom. Rectangles are left, top, right, bottom.

PRIMARY, UPPER = (0, 0, 3440, 1440), (988, -2560, 2428, 0)   # the measured layout


def test_beyond(logic):
    def b(own, edge, *others):
        return logic('beyond', *own, edge, *[v for o in others for v in o])[0]
    assert b(UPPER, 3, PRIMARY) == 1 and b(PRIMARY, 3, UPPER) == 0   # stacked
    assert b(PRIMARY, 1, UPPER) == 1                                  # top of the lower one
    assert b((0, 0, 1920, 1080), 2, (1920, 0, 3840, 1080)) == 1       # side by side
    assert b((0, 0, 1920, 1080), 3, (1920, 0, 3840, 1080)) == 0
    assert b((0, 0, 1920, 1080), 2, (1920, 1000, 3840, 2080)) == 1    # partly facing counts
    assert b((0, 0, 1920, 1080), 2, (1920, 1080, 3840, 2160)) == 0    # corners only
    assert b((-1920, 0, 0, 1080), 0) == 0                             # negative coordinates, alone
    assert b((0, 0, 1920, 1080), 3, (1920, 0, 3840, 1080), (0, 1080, 1920, 2160)) == 1


def test_facing_mask_has_a_bit_for_each_edge_beyond_which_a_display_lies(logic):
    def mask(own, *others):
        return logic('facing', *own, *[v for o in others for v in o])[0]
    assert mask(PRIMARY) == 0                                          # one display
    assert mask(PRIMARY, UPPER) == 1 << 1                              # above: top
    assert mask(UPPER, PRIMARY) == 1 << 3                              # below: bottom
    assert mask((0, 0, 1920, 1080), (1920, 1000, 3840, 2080)) == 1 << 2   # partly facing counts
    assert mask((0, 0, 1920, 1080), (1920, 1080, 3840, 2160)) == 0        # corners only
    assert mask((0, 0, 1920, 1080), (-1920, 0, 0, 1080), (0, -1080, 1920, 0)) == (1 << 0) | (1 << 1)


def test_hidden_window_near_another_display(logic):
    # Where a taskbar's window would lie once slid off its display, and
    # whether another display touches that place. Windows gives a window that
    # is on no display the scaling of the nearest one, and one that touches
    # counts as near (measured: primary (0,0,3440,1440) at 125%, the other
    # display (3440,-418,4880,2142) at 200% beside it and reaching higher; the
    # primary's taskbar, hidden off its top edge, took 200%).
    def near(own, edge, thickness, *others):
        return logic('near', *own, edge, thickness, *[v for o in others for v in o])[0]
    side = (3440, -418, 4880, 2142)
    assert near(PRIMARY, 1, 60, side) == 1            # the measured case
    assert near(PRIMARY, 3, 60, side) == 1            # it reaches lower as well
    assert near(PRIMARY, 0, 60, side) == 0            # the far side
    assert near(PRIMARY, 2, 60, side) == 1            # facing it: held, and near
    assert near(UPPER, 3, 60, PRIMARY) == 1           # stacked
    level = (3440, 0, 4880, 1440)                     # beside it, same top and bottom:
    assert near(PRIMARY, 1, 60, level) == 1           # touching at a corner counts too
    assert near(PRIMARY, 1, 60, (3442, -418, 4880, 2142)) == 0   # a gap between them
    assert near(PRIMARY, 1, 60) == 0                  # one display


def test_thickness_is_the_size_across_the_docked_edge(logic):
    assert [logic('thickness', 60, 1080, edge)[0] for edge in range(4)] == [60, 1080, 60, 1080]


def test_band_past_each_edge(logic):
    own = (0, 0, 1920, 1080)
    assert logic('band', *own, 0, 1) == [-1, 0, 0, 1080]
    assert logic('band', *own, 1, 48) == [0, -48, 1920, 0]
    assert logic('band', *own, 2, 60) == [1920, 0, 1980, 1080]
    assert logic('band', *own, 3, 1) == [0, 1080, 1920, 1081]


def test_hidden_offset_moves_a_window_back_onto_its_display(logic):
    display = (0, 0, 1920, 1080)
    assert logic('offset', *display, 0, 0, 1920, 48) == [0, 0, 0]          # shown
    assert logic('offset', *display, 0, -46, 1920, 2) == [0, 46, 46]       # hidden off the top
    assert logic('offset', *display, 0, 1078, 1920, 1126) == [0, -46, 46]  # off the bottom
    assert logic('offset', *display, -58, 0, 2, 1080) == [58, 0, 58]       # off the left
    assert logic('offset', *display, 1918, 0, 1978, 1080) == [-58, 0, 58]  # off the right


def test_place_held_window_stays_and_its_content_slides(logic):
    # place shownX shownY width height edge held hiddenPx
    #   -> x y  region(l t r b) clipped  contentDx contentDy
    # A held taskbar's window never leaves its display. Its content, a child
    # window, slides inside it toward the edge and is clipped by the window,
    # and the region keeps only the band the content still covers.
    def place(hidden):
        return logic('place', 988, -60, 1440, 60, 3, 1, hidden)
    assert place(0) == [988, -60, 0, 0, 0, 0, 0, 0, 0]              # shown: nothing changed
    assert place(10) == [988, -60, 0, 10, 1440, 60, 1, 0, 10]       # content 10 px down, 50 showing
    assert place(58) == [988, -60, 0, 58, 1440, 60, 1, 0, 58]
    assert place(60) == [988, -60, 0, 60, 1440, 60, 1, 0, 60]       # all of it past the edge


def test_place_not_held_slides_the_window_all_the_way(logic):
    assert logic('place', 0, 1392, 3440, 48, 3, 0, 46) == [0, 1438, 0, 0, 3440, 2, 1, 0, 0]


def test_place_held_on_each_edge(logic):
    # 60 px thick, held, 20 hidden: window in place, content 20 px toward the edge.
    assert logic('place', 0, 0, 60, 1080, 0, 1, 20) == [0, 0, 0, 0, 40, 1080, 1, -20, 0]          # left
    assert logic('place', 0, 0, 1920, 60, 1, 1, 20) == [0, 0, 0, 0, 1920, 40, 1, 0, -20]          # top
    assert logic('place', 1860, 0, 60, 1080, 2, 1, 20) == [1860, 0, 20, 0, 60, 1080, 1, 20, 0]    # right
    assert logic('place', 0, 1020, 1920, 60, 3, 1, 20) == [0, 1020, 0, 20, 1920, 60, 1, 0, 20]    # bottom


def test_held_window_never_leaves_its_display(logic):
    for edge, shown in ((0, (0, 0)), (1, (0, 0)), (2, (1860, 0)), (3, (0, 1020))):
        size = (60, 1080) if edge in (0, 2) else (1920, 60)
        for hidden in (0, 1, 30, 59, 60):
            x, y, *_ = logic('place', *shown, *size, edge, 1, hidden)
            assert (x, y) == shown


def test_strip_scales_with_dpi(logic):
    assert logic('strip', *UPPER, 988, -60, 2428, 0, 3, 8, 120) == [988, -10, 2428, 0]
    assert logic('strip', *PRIMARY, 0, 1392, 3440, 1440, 3, 8, 96) == [0, 1432, 3440, 1440]
    assert logic('strip', 0, 0, 1920, 1080, 0, 0, 48, 1080, 0, 8, 96) == [0, 0, 8, 1080]   # left


def test_dwell_and_rate(logic):
    assert [logic('dwell', v)[0] for v in (0, 150, 400)] == [150, 150, 400]
    assert [logic('fps', *v)[0] for v in ((60, 90), (240, 90), (240, 240), (0, 90))] == [60, 90, 240, 60]


# ---- Quick Settings (#10) ----------------------------------------------------

def test_panel_open_only_when_visible_uncloaked_and_on_a_display(logic):
    # visible, cloaked, on a display
    cases = [(v, c, d) for v in (0, 1) for c in (0, 1) for d in (0, 1)]
    assert [logic('panel', *case)[0] for case in cases] == [0, 0, 0, 0, 0, 1, 0, 0]


# ---- one record per taskbar window -------------------------------------------

def test_records_follow_windows(logic):
    # diff nHave have... nSeen seen...  ->  nAdd adds... nDrop drops...
    assert logic('diff', 2, 1, 2, 2, 2, 3) == [1, 3, 1, 1]   # have {1,2}, seen {2,3}
    assert logic('diff', 0, 2, 5, 6) == [2, 5, 6, 0]         # both new
    assert logic('diff', 2, 5, 6, 0) == [0, 2, 5, 6]         # both gone
    assert logic('diff', 2, 5, 6, 2, 6, 5) == [0, 0]         # same windows, other order


def test_a_taskbar_belongs_to_the_display_whose_edge_it_reaches(logic):
    # belongs display(4) bar(4) edge. Shown or hidden, the secondary measured
    # on the stacked layout is the upper display's, never the primary's.
    for bar in ((988, -60, 2428, 0), (988, -2, 2428, 58), (988, -32, 2428, 28)):
        assert logic('belongs', *UPPER, *bar, 3) == [1]
        assert logic('belongs', *PRIMARY, *bar, 3) == [0]
    for bar in ((0, 1392, 3440, 1440), (0, 1438, 3440, 1486)):
        assert logic('belongs', *PRIMARY, *bar, 3) == [1]
    # Two displays of one width, stacked: the taskbar straddling the seam is
    # the upper one's bottom taskbar, and the lower one's top taskbar.
    upper, lower, bar = (0, -1080, 1920, 0), (0, 0, 1920, 1080), (0, -2, 1920, 46)
    assert logic('belongs', *upper, *bar, 3) == [1] and logic('belongs', *lower, *bar, 3) == [0]
    assert logic('belongs', *lower, *bar, 1) == [1] and logic('belongs', *upper, *bar, 1) == [0]
    # Left and right edges.
    assert logic('belongs', 0, 0, 1920, 1080, -46, 0, 2, 1080, 0) == [1]
    assert logic('belongs', 0, 0, 1920, 1080, 1918, 0, 1966, 1080, 2) == [1]


def test_a_completely_hidden_taskbar_still_belongs_to_its_display(logic):
    # "Hide completely" parks the window just past the edge, touching it.
    assert logic('belongs', 0, 0, 3440, 1440, -48, 0, 0, 1440, 0) == [1]          # left
    assert logic('belongs', 0, 0, 3440, 1440, 0, -48, 3440, 0, 1) == [1]          # top
    assert logic('belongs', 0, 0, 3440, 1440, 3440, 0, 3488, 1440, 2) == [1]      # right
    assert logic('belongs', 0, 0, 3440, 1440, 0, 1440, 3440, 1488, 3) == [1]      # bottom
    # ...and not to the display it is parked on.
    assert logic('belongs', 3440, 0, 5360, 1440, 3440, 0, 3488, 1440, 2) == [0]


def test_held_strip_is_at_least_twelve_pixels(logic):
    # The pointer crosses a held edge at speed; 8 px was too thin to rest in.
    assert [logic('heldstrip', v)[0] for v in (1, 8, 12, 30)] == [12, 12, 12, 30]


def test_a_position_on_another_display_is_not_this_taskbars(logic):
    # After the upper display moved 28 px left, Windows asks for the taskbar
    # at its new place. That is not a position on the display the record knows.
    old_display, new_bar = (988, -2560, 2428, 0), (960, -2, 2400, 58)
    assert logic('belongs', *old_display, *new_bar, 3) == [0]
    assert logic('belongs', 960, -2560, 2400, 0, *new_bar, 3) == [1]


def test_auto_hide_off_warning_waits_for_it_to_stay_off(logic):
    # offwarn offSince now waitMs. Moving the taskbar to another edge reports
    # auto-hide off for a moment; only a lasting "off" is worth a warning.
    assert logic('offwarn', 0, 100000, 15000) == [0]        # on
    assert logic('offwarn', 90000, 100000, 15000) == [0]    # off for 10 s
    assert logic('offwarn', 85000, 100000, 15000) == [1]    # off for 15 s


def test_hidden_target(logic):
    # target thickness hideFully held -> pixels of thickness to hide
    assert logic('target', 48, 1, 0) == [48]   # hide completely, nothing beyond the edge
    assert logic('target', 48, 0, 0) == [46]   # leave Windows' 2 px sliver
    # Held: nothing is left showing, whatever the setting. A held taskbar's
    # sliver would be rows from its middle, which show as a line of icon tops.
    assert logic('target', 60, 1, 1) == [60]
    assert logic('target', 60, 0, 1) == [60]


# ---- from the audit against taskbar.dll --------------------------------------

def test_only_a_flashing_button_makes_a_burst(logic):
    # Request 0x11 (17) is the only one a flashing button sends. Anything else
    # (Start is 2, a flyout 4, the pointer 0xf) is the user, and is never held
    # back: opening Start twice in a row must show the taskbar twice.
    assert burst(logic, (0, 2, 0, 0), (100, 2, 0, 0), (200, 15, 0, 0)) == [1, 1, 1]
    # ...and does not open a burst that a later flash would then be "repeating".
    assert burst(logic, (0, 2, 0, 0), (100, 17, 0, 0), (5700, 17, 0, 0)) == [1, 0, 2]


def test_windows_veto_is_overridden_only_inside_a_flash_burst(logic):
    # vetooff lastUnhide holdUntil request now gapMs
    # Windows refuses to hide for several reasons (a flashing button, an open
    # jump list or task-list flyout). The mod overrides the refusal only for
    # the flashing button: a burst exists, its hold has run out, and the
    # flashing is still going on.
    assert logic('vetooff', 0, 0, -1, 5000, 10000) == [0]           # no burst at all
    assert logic('vetooff', 1000, 2500, 17, 2000, 10000) == [0]     # still inside the hold
    assert logic('vetooff', 1000, 2500, 17, 3000, 10000) == [1]     # hold over, still flashing
    assert logic('vetooff', 1000, 2500, 17, 11001, 10000) == [0]    # flashing stopped
