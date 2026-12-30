/* Lookout, the window (topics/lookout.md). It shows what Warden says and gives no orders. What
   is drawn is laid out by the view (strip.c); here it is only painted. */

#include "pipe.h"
#include "picture.h"
#include "plot.h"
#include "session.h"
#include "strip.h"
#include "titlebar.h"

#include <commctrl.h>
#include <dwmapi.h>
#include <shellapi.h>
#include <shellscalingapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windowsx.h>

#define TICK 1                  /* the timer: clocks, and a Warden that is asked again */
#define ANSWER 2                /* the timer: how long the menu waits for Warden's snapshot */
#define ANSWER_WAIT 1000        /* milliseconds */
#define WM_ANSWERED (WM_APP + 100)
#define MENU_TOP 1
#define MENU_CLOSE 2
#define MENU_NOW 3
#define MENU_BACK 4
#define MENU_ON 5
#define MENU_DAY 6
#define MENU_VIEW 10            /* and the views after it */
#ifndef DWMWA_USE_IMMERSIVE_DARK_MODE
#define DWMWA_USE_IMMERSIVE_DARK_MODE 20
#endif

typedef enum { VIEW_STRIP, VIEW_CHART, VIEW_LANES, VIEWS } view_name;

/* Every view's titlebar is Lookout's, and the frame around it Windows' (topics/lookout.md
   section 3c): the icon, which opens Windows' window menu; the view's top line; minimise,
   maximise in the larger views, and close. Where they are is titlebar.c's. */
/* The strip's height with its top line in the titlebar: the line's margin, height and gap below
   (8, 18 and 6) give way to the titlebar and a gap below it. */
#define STRIP_OWN_HEIGHT (STRIP_HEIGHT - 32 + CAPTION + 6)

static const struct {
    const wchar_t *section;     /* of the settings */
    const wchar_t *says;        /* in the menu */
    DWORD style;
    int width, height, least_width, least_height;   /* of the client area, at 96 dots an inch */
    int on_top;                 /* to begin with */
} VIEW[VIEWS] = {
    [VIEW_STRIP] = { L"strip", L"&Compact strip\t1", WS_OVERLAPPEDWINDOW & ~WS_MAXIMIZEBOX,
                     STRIP_WIDTH, STRIP_OWN_HEIGHT, STRIP_WIDTH * 2 / 3, STRIP_OWN_HEIGHT, 1 },
    [VIEW_CHART] = { L"chart", L"&Stacked chart and jobs\t2", WS_OVERLAPPEDWINDOW,
                     PLOT_WIDTH, PLOT_HEIGHT, PLOT_LEAST_WIDTH, PLOT_LEAST_HEIGHT, 0 },
    [VIEW_LANES] = { L"lanes", L"&Lanes and queue\t3", WS_OVERLAPPEDWINDOW,
                     PLOT_WIDTH, PLOT_HEIGHT, PLOT_LEAST_WIDTH, PLOT_LEAST_HEIGHT, 0 }
};

/* There is one window, and one of each of these. */
static struct {
    HWND window, tips;
    pipe_link *pipe;
    unsigned connection;
    session session;
    picture picture;
    const theme *theme;
    HFONT font[FONTS];
    HFONT glyphs;               /* Windows' own, for the strip's buttons */
    HICON icon;                 /* the small one, at the window's DPI */
    button_name hot, pressed;   /* under the mouse; held down */
    bool active;
    bool accent_shown;          /* Windows shows its accent colour on title bars, */
    unsigned accent;            /* this one, 0xRRGGBB */
    bool contrast;              /* a High Contrast theme is on */
    theme caption;              /* the strip's titlebar's colours, as last worked out */
    HDC measure;               /* a screen's, to measure texts with */
    int dpi;
    int asked_light;            /* 1 for light, 0 for dark, -1 for as Windows says */
    bool on_top;
    bool placing;               /* a saved place is being taken, which has its size already */
    view_name view;
    stretch time;               /* what the larger views show */
    box plot;                   /* and where, as last painted */
    bool mouse;                 /* it is over the window, at: */
    POINT at;
    bool drags;                 /* the plot is drawn along with it */
    int wheel;                  /* what is left of a notch */
    bool menu_waits;            /* the menu is to open once Warden has said what kept the machine */
    POINT menu_at;              /* busy, here on the screen */
    wchar_t tip[1024];          /* the one that is out, or nothing */
    wchar_t settings[MAX_PATH];
} our;

static double seconds_now(void)
{
    FILETIME f;
    GetSystemTimePreciseAsFileTime(&f);
    ULARGE_INTEGER t = { .LowPart = f.dwLowDateTime, .HighPart = f.dwHighDateTime };
    return (double)(t.QuadPart - 116444736000000000ULL) / 1e7;  /* from 1601 to 1970 */
}

static void widen(const char *text, wchar_t *to, int room)
{
    if (!MultiByteToWideChar(CP_UTF8, 0, text, -1, to, room))
        to[room - 1] = 0;       /* cut short */
}

/* ------------------------------------------------------------------ settings */

/* The window's settings are all that Lookout keeps: the view, and for each view where it is and
   whether it stays on top. */
static void find_settings(void)
{
    wchar_t local[MAX_PATH];
    DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", local, ARRAYSIZE(local));
    if (n == 0 || n >= ARRAYSIZE(local))
        return;
    _snwprintf_s(our.settings, ARRAYSIZE(our.settings), _TRUNCATE, L"%s\\Lanes", local);
    CreateDirectoryW(our.settings, NULL);
    _snwprintf_s(our.settings, ARRAYSIZE(our.settings), _TRUNCATE, L"%s\\Lanes\\lookout.ini", local);
}

static int read_setting(const wchar_t *section, const wchar_t *name, int otherwise)
{
    wchar_t text[32];
    if (!our.settings[0])
        return otherwise;
    GetPrivateProfileStringW(section, name, L"", text, ARRAYSIZE(text), our.settings);
    return text[0] ? _wtoi(text) : otherwise;
}

static void write_setting(const wchar_t *section, const wchar_t *name, int value)
{
    wchar_t text[32];
    if (!our.settings[0])
        return;
    _snwprintf_s(text, ARRAYSIZE(text), _TRUNCATE, L"%d", value);
    WritePrivateProfileStringW(section, name, text, our.settings);
}

static void no_memory(void)
{
    MessageBoxW(NULL, L"Lookout has run out of memory and ends.", L"Lookout", MB_OK | MB_ICONERROR | MB_SYSTEMMODAL);
}

static void keep_place(void)
{
    const wchar_t *section = VIEW[our.view].section;
    WINDOWPLACEMENT p = { .length = sizeof p };
    if (!GetWindowPlacement(our.window, &p))
        return;
    write_setting(section, L"left", p.rcNormalPosition.left);
    write_setting(section, L"top", p.rcNormalPosition.top);
    write_setting(section, L"right", p.rcNormalPosition.right);
    write_setting(section, L"bottom", p.rcNormalPosition.bottom);
    write_setting(section, L"dpi", (int)GetDpiForWindow(our.window));
    write_setting(section, L"whole_screen", p.showCmd == SW_SHOWMAXIMIZED || p.flags & WPF_RESTORETOMAXIMIZED);
    write_setting(section, L"on_top", our.on_top);
    write_setting(L"window", L"view", our.view);
}

/* The size of the whole window for a client area given at 96 dots an inch. The strip's client
   area takes in the titlebar and the frame above it; a larger view's size is given under
   Windows' titlebar, which it takes in, and so its window keeps the size it had with it. */
static SIZE outer_size(view_name view, int width, int height, UINT dpi)
{
    RECT r = { 0, 0, MulDiv(width, (int)dpi, 96), MulDiv(height, (int)dpi, 96) };
    AdjustWindowRectExForDpi(&r, VIEW[view].style, FALSE, 0, dpi);
    if (view == VIEW_STRIP)
        r.top = 0;
    return (SIZE){ r.right - r.left, r.bottom - r.top };
}

/* Move a place of the window, not its size, to where the nearest screen has room for it. */
static void onto_screen(RECT *r)
{
    MONITORINFO m = { .cbSize = sizeof m };
    if (!GetMonitorInfoW(MonitorFromRect(r, MONITOR_DEFAULTTONEAREST), &m))
        return;
    /* A placement counts from the corner of the work area, and not of the screen. */
    OffsetRect(&m.rcWork, m.rcMonitor.left - m.rcWork.left, m.rcMonitor.top - m.rcWork.top);
    if (r->right > m.rcWork.right)
        OffsetRect(r, m.rcWork.right - r->right, 0);
    if (r->bottom > m.rcWork.bottom)
        OffsetRect(r, 0, m.rcWork.bottom - r->bottom);
    if (r->left < m.rcWork.left)
        OffsetRect(r, m.rcWork.left - r->left, 0);
    if (r->top < m.rcWork.top)
        OffsetRect(r, 0, m.rcWork.top - r->top);
}

/* The DPI of the screen that a place is on, or is nearest to. */
static int dpi_at(const RECT *r)
{
    UINT x = 0, y = 0;
    return SUCCEEDED(GetDpiForMonitor(MonitorFromRect(r, MONITOR_DEFAULTTONEAREST), MDT_EFFECTIVE_DPI, &x, &y)) ? (int)x : our.dpi;
}

/* Where the view was last, or its first size where the window stands. A place is kept in the dots
   of its screen, with their DPI: it is scaled only if that screen's is another now. */
static void take_place(int show)
{
    const wchar_t *section = VIEW[our.view].section;
    WINDOWPLACEMENT p = { .length = sizeof p };
    if (!GetWindowPlacement(our.window, &p))
        return;
    RECT r = { read_setting(section, L"left", 0), read_setting(section, L"top", 0),
               read_setting(section, L"right", 0), read_setting(section, L"bottom", 0) };
    if (r.right <= r.left || r.bottom <= r.top) {
        SIZE size = outer_size(our.view, VIEW[our.view].width, VIEW[our.view].height, (UINT)our.dpi);
        r = p.rcNormalPosition;
        r.right = r.left + size.cx;
        r.bottom = r.top + size.cy;
    } else {
        int kept = read_setting(section, L"dpi", 0), dpi = dpi_at(&r);
        if (kept > 0 && kept != dpi) {
            r.right = r.left + MulDiv(r.right - r.left, dpi, kept);
            r.bottom = r.top + MulDiv(r.bottom - r.top, dpi, kept);
        }
    }
    onto_screen(&r);
    p.rcNormalPosition = r;
    p.flags = 0;
    p.showCmd = (UINT)show;
    /* SW_SHOWDEFAULT is what a program is given that was started with no word on it, as by start.py. */
    if ((show == SW_SHOWNORMAL || show == SW_SHOWDEFAULT) && VIEW[our.view].style & WS_MAXIMIZEBOX && read_setting(section, L"whole_screen", 0))
        p.showCmd = SW_SHOWMAXIMIZED;
    our.placing = true;
    SetWindowPlacement(our.window, &p);
    our.placing = false;
}

static void stay_on_top(bool on)
{
    our.on_top = on;
    SetWindowPos(our.window, on ? HWND_TOPMOST : HWND_NOTOPMOST, 0, 0, 0, 0,
                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
}

/* ------------------------------------------------------------------ looks */

static void choose_theme(void)
{
    DWORD light = 1, size = sizeof light;
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize",
                 L"AppsUseLightTheme", RRF_RT_REG_DWORD, NULL, &light, &size);
    if (our.asked_light >= 0)
        light = (DWORD)our.asked_light;
    our.theme = light ? &THEME_LIGHT : &THEME_DARK;
    BOOL dark = !light;
    DwmSetWindowAttribute(our.window, DWMWA_USE_IMMERSIVE_DARK_MODE, &dark, sizeof dark);
    /* Whether title bars have the accent colour, and which: "Show accent colour on title bars"
       is DWM's ColorPrevalence, and the colour its AccentColor, 0xAABBGGRR; without that, the
       colour DWM is given. */
    DWORD shown = 0, accent = 0, colour = 0;
    BOOL opaque = FALSE;
    size = sizeof shown;
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\DWM", L"ColorPrevalence", RRF_RT_REG_DWORD, NULL,
                 &shown, &size);
    size = sizeof accent;
    if (RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\DWM", L"AccentColor", RRF_RT_REG_DWORD,
                     NULL, &accent, &size) == ERROR_SUCCESS)
        our.accent = (accent & 0xFF) << 16 | (accent & 0xFF00) | (accent >> 16 & 0xFF);
    else if (SUCCEEDED(DwmGetColorizationColor(&colour, &opaque)))
        our.accent = colour & 0xFFFFFF;
    else
        shown = 0;
    our.accent_shown = shown == 1;
    HIGHCONTRASTW contrast = { .cbSize = sizeof contrast };
    our.contrast = SystemParametersInfoW(SPI_GETHIGHCONTRAST, sizeof contrast, &contrast, 0)
                   && contrast.dwFlags & HCF_HIGHCONTRASTON;
}

/* One of Windows' own colours, as 0xRRGGBB. */
static unsigned system_colour(int which)
{
    COLORREF c = GetSysColor(which);
    return (unsigned)GetRValue(c) << 16 | (unsigned)GetGValue(c) << 8 | GetBValue(c);
}

/* The strip's titlebar's colours, as Windows 10 draws its own (topics/lookout.md section 3c):
   measured, since Windows says them nowhere. Black while active and #2B2B2B while not in the
   dark, white in the light; the accent colour while active, where title bars show it, and the
   line along the top then in it too, as Windows draws its frame. Under a High Contrast theme
   they are that theme's, which Windows does say. */
static const theme *caption_theme(void)
{
    const theme *t = our.theme;
    our.caption = *t;
    if (our.contrast) {
        our.caption.surface = system_colour(our.active ? COLOR_ACTIVECAPTION : COLOR_INACTIVECAPTION);
        our.caption.ink = our.caption.soft = system_colour(our.active ? COLOR_CAPTIONTEXT : COLOR_INACTIVECAPTIONTEXT);
        our.caption.line = system_colour(COLOR_WINDOWFRAME);
    } else if (our.active && our.accent_shown) {
        our.caption.surface = our.accent;
        our.caption.ink = our.caption.soft = ink_on(our.accent);
        our.caption.line = our.accent;
    } else {
        our.caption.surface = t == &THEME_LIGHT ? 0xFFFFFF : our.active ? 0x000000 : 0x2B2B2B;
    }
    return &our.caption;
}

static void drop_fonts(void)
{
    for (int i = 0; i < FONTS; i++) {
        if (our.font[i])
            DeleteObject(our.font[i]);
        our.font[i] = NULL;
    }
    if (our.glyphs)
        DeleteObject(our.glyphs);
    our.glyphs = NULL;
}

static void make_fonts(void)
{
    static const struct { int points, weight; } FONT[FONTS] = {
        [FONT_TEXT] = { 9, FW_NORMAL }, [FONT_STRONG] = { 10, FW_SEMIBOLD }, [FONT_SMALL] = { 8, FW_NORMAL }
    };
    SelectObject(our.measure, GetStockObject(SYSTEM_FONT));     /* so that none in use is deleted */
    drop_fonts();
    for (int i = 0; i < FONTS; i++)
        our.font[i] = CreateFontW(-MulDiv(FONT[i].points, our.dpi, 72), 0, 0, 0, FONT[i].weight, 0, 0, 0,
                                  DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY,
                                  DEFAULT_PITCH | FF_DONTCARE, L"Segoe UI");
    /* Windows' titlebars draw their buttons' glyphs in this font, 10 dots high at 96 an inch. */
    our.glyphs = CreateFontW(-MulDiv(10, our.dpi, 96), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET,
                             OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_DONTCARE,
                             L"Segoe MDL2 Assets");
    /* And the small icon, at the size Windows gives it at this DPI. */
    int side = GetSystemMetricsForDpi(SM_CXSMICON, (UINT)our.dpi);
    if (our.icon)
        DestroyIcon(our.icon);
    our.icon = LoadImageW(GetModuleHandleW(NULL), MAKEINTRESOURCEW(1), IMAGE_ICON, side, side, LR_DEFAULTCOLOR);
}

static int measure(void *with, font_name font, const char *text)
{
    wchar_t wide[160];          /* the longest that a view measures (lanes.c) */
    SIZE size = { 0, 0 };
    (void)with;
    widen(text, wide, ARRAYSIZE(wide));
    SelectObject(our.measure, our.font[font]);
    GetTextExtentPoint32W(our.measure, wide, (int)wcslen(wide), &size);
    return size.cx;
}

static COLORREF gdi_colour(unsigned c)
{
    return RGB(c >> 16 & 0xFF, c >> 8 & 0xFF, c & 0xFF);
}

static void say_tip(void);

static int line_width(void)
{
    return max(1, MulDiv(1, our.dpi, 96));
}

/* Slanted lines, where x + y is a whole number of steps of the window: so those of one rectangle
   go on in the next. GDI's own hatch brush came out black on white in the buffer. */
static void paint_hatch(HDC dc, RECT r, COLORREF colour)
{
    int step = max(4, MulDiv(7, our.dpi, 96)), kept = SaveDC(dc);
    HPEN pen = CreatePen(PS_SOLID, line_width(), colour);
    IntersectClipRect(dc, r.left, r.top, r.right, r.bottom);
    SelectObject(dc, pen);
    for (int sum = (r.left + r.top) / step * step; sum <= r.right + r.bottom; sum += step) {
        int from = max(r.left, sum - r.bottom) - 2, to = min(r.right, sum - r.top) + 2;
        MoveToEx(dc, from, sum - from, NULL);
        LineTo(dc, to, sum - to);
    }
    RestoreDC(dc, kept);
    DeleteObject(pen);
}

/* A brush of one step of the grid of dots, two colours deep: a dot is the text's colour and all
   else the background's. It is made anew when the DPI changes. */
static HBRUSH dots_brush(int step, int size)
{
    static HBRUSH brush;
    static int made;
    if (brush && made == step)
        return brush;
    BYTE bits[64 * 8];
    int row = (step + 15) / 16 * 2;     /* bytes: a row begins on a word */
    if (step > 64)
        return NULL;
    memset(bits, 0xFF, sizeof bits);
    for (int y = 0; y < size; y++)
        for (int x = 0; x < size; x++)
            bits[y * row + x / 8] &= (BYTE)~(0x80 >> x % 8);
    HBITMAP one = CreateBitmap(step, step, 1, 1, bits);
    if (brush)
        DeleteObject(brush);
    brush = CreatePatternBrush(one);
    made = step;
    DeleteObject(one);
    return brush;
}

/* A dot of the line's width at each point of a grid, inside a frame if there is one. The grid is the
   window's, not the shape's, so that the dots of neighbouring shapes line up. A dot is cut off at
   the shape's edge, and the next shape has the rest of it. One call for each dot took some 200 ms
   for a maximised view, while the machine is busiest (the review of 0.33.0, LK-6): so a brush
   cuts the dots out in black, and then puts their colour there. */
static void paint_dots(HDC dc, RECT r, COLORREF colour, bool framed)
{
    int step = max(3, MulDiv(4, our.dpi, 96)), size = line_width();
    if (framed) {
        SetDCBrushColor(dc, colour);
        FrameRect(dc, &r, GetStockObject(DC_BRUSH));
        InflateRect(&r, -size, -size);
    }
    HBRUSH dots = dots_brush(step, size);
    if (!dots || r.right <= r.left || r.bottom <= r.top)
        return;
    const DWORD AND_PATTERN = 0x00A000C9, OR_PATTERN = 0x00FA0089;      /* DPa and DPo */
    int kept = SaveDC(dc);
    SelectObject(dc, dots);
    SetBrushOrgEx(dc, 0, 0, NULL);
    SetTextColor(dc, RGB(0, 0, 0));
    SetBkColor(dc, RGB(255, 255, 255));
    PatBlt(dc, r.left, r.top, r.right - r.left, r.bottom - r.top, AND_PATTERN);
    SetTextColor(dc, colour);
    SetBkColor(dc, RGB(0, 0, 0));
    PatBlt(dc, r.left, r.top, r.right - r.left, r.bottom - r.top, OR_PATTERN);
    RestoreDC(dc, kept);
}

static void paint_shape(HDC dc, const shape *s)
{
    static const UINT ALIGN[] = { [ALIGN_LEFT] = DT_LEFT, [ALIGN_RIGHT] = DT_RIGHT, [ALIGN_CENTRE] = DT_CENTER };
    RECT r = { s->at.x, s->at.y, s->at.x + s->at.w, s->at.y + s->at.h };
    if (s->kind == SHAPE_TEXT) {
        wchar_t wide[128];
        if (!s->text[0])
            return;
        widen(s->text, wide, ARRAYSIZE(wide));
        SelectObject(dc, our.font[s->font]);
        SetTextColor(dc, gdi_colour(s->colour));
        DrawTextW(dc, wide, -1, &r, ALIGN[s->align] | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX | DT_END_ELLIPSIS);
        return;
    }
    SetDCBrushColor(dc, gdi_colour(s->colour));
    if (s->kind == SHAPE_FILL) {
        FillRect(dc, &r, GetStockObject(DC_BRUSH));
        return;
    }
    if (s->kind == SHAPE_HATCH) {
        paint_hatch(dc, r, gdi_colour(s->colour));
        return;
    }
    if (s->kind == SHAPE_DOTS || s->kind == SHAPE_GRID) {
        paint_dots(dc, r, gdi_colour(s->colour), s->kind == SHAPE_DOTS);
        return;
    }
    FrameRect(dc, &r, GetStockObject(DC_BRUSH));
    if (s->kind == SHAPE_CROSS) {
        HPEN pen = CreatePen(PS_SOLID, line_width(), gdi_colour(s->colour));
        HGDIOBJ was = SelectObject(dc, pen);
        MoveToEx(dc, r.left, r.top, NULL);
        LineTo(dc, r.right - 1, r.bottom - 1);
        MoveToEx(dc, r.left, r.bottom - 1, NULL);
        LineTo(dc, r.right - 1, r.top);
        SelectObject(dc, was);
        DeleteObject(pen);
    }
}

/* ------------------------------------------------------------------ the strip's titlebar */

static int at_dpi(int length)
{
    return MulDiv(length, our.dpi, 96);
}

static int client_width(void)
{
    RECT r;
    GetClientRect(our.window, &r);
    return r.right;
}

static int icon_side(void)
{
    return GetSystemMetricsForDpi(SM_CXSMICON, (UINT)our.dpi);
}

/* Of Windows' frame, which resizes at the sides and below. */
static int frame_thickness(void)
{
    return GetSystemMetricsForDpi(SM_CYSIZEFRAME, (UINT)our.dpi) + GetSystemMetricsForDpi(SM_CXPADDEDBORDER, (UINT)our.dpi);
}

/* The titlebar as it is now; titlebar.c says where its parts are. */
static titlebar bar_of(int width)
{
    return (titlebar){ width, our.dpi, icon_side(), frame_thickness(), our.view != VIEW_STRIP, IsZoomed(our.window) != 0 };
}

static button_name button_at(int x, int y)
{
    titlebar bar = bar_of(client_width());
    return titlebar_button_at(&bar, x, y);
}

/* `part` of the way from `ground` to `ink`, in tenths. */
static unsigned blend(unsigned ground, unsigned ink, int part)
{
    unsigned c = 0;
    for (int shift = 0; shift < 24; shift += 8) {
        int g = ground >> shift & 0xFF, i = ink >> shift & 0xFF;
        c |= (unsigned)(g + (i - g) * part / 10) << shift;
    }
    return c;
}

/* The icon and the buttons, over the view's picture, as Windows' own titlebars have them:
   a grey wash under the mouse, the close button red; the glyphs faint while the window is not
   active. */
static void paint_caption(HDC dc, int width)
{
    const theme *t = caption_theme();
    titlebar bar = bar_of(width);
    int side = bar.icon;
    if (our.icon)
        DrawIconEx(dc, at_dpi(BEFORE_ICON), (at_dpi(CAPTION) - side) / 2, our.icon, side, side, 0, NULL, DI_NORMAL);
    /* Maximise is restore while the window is maximised. */
    static const wchar_t GLYPH[] = { [BUTTON_MINIMISE] = 0xE921, [BUTTON_MAXIMISE] = 0xE922, [BUTTON_CLOSE] = 0xE8BB };
    SelectObject(dc, our.glyphs);
    for (button_name b = BUTTON_MINIMISE; b <= BUTTON_CLOSE; b++) {
        if (!titlebar_has(&bar, b))
            continue;
        box at = titlebar_button(&bar, b);
        RECT r = { at.x, at.y, at.x + at.w, at.y + at.h };
        bool hot = our.hot == b && (!our.pressed || our.pressed == b), down = hot && our.pressed == b;
        unsigned ground = t->surface, ink = our.active ? t->ink : t->soft;
        if (hot && our.contrast) {
            ground = system_colour(COLOR_HIGHLIGHT);
            ink = system_colour(COLOR_HIGHLIGHTTEXT);
        } else if (hot && b == BUTTON_CLOSE) {
            ground = down ? 0xF1707A : 0xE81123;
            ink = 0xFFFFFF;
        } else if (hot) {
            ground = blend(t->surface, t->ink, down ? 2 : 1);
        }
        SetDCBrushColor(dc, gdi_colour(ground));
        FillRect(dc, &r, GetStockObject(DC_BRUSH));
        SetTextColor(dc, gdi_colour(ink));
        wchar_t glyph[2] = { b == BUTTON_MAXIMISE && IsZoomed(our.window) ? 0xE923 : GLYPH[b], 0 };
        DrawTextW(dc, glyph, 1, &r, DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX);
    }
    /* Windows 10 draws a line of the frame at the sides and below, and none above, where the
       client area now is: one in the colour of the strip's lines stands for it, or of the
       accent while Windows draws the frame in it. */
    if (!IsZoomed(our.window)) {
        RECT top = { 0, 0, width, line_width() };
        SetDCBrushColor(dc, gdi_colour(t->line));
        FillRect(dc, &top, GetStockObject(DC_BRUSH));
    }
}

/* What Windows is told of a point of the client area. */
static LRESULT caption_hit(POINT at)
{
    titlebar bar = bar_of(client_width());
    switch (titlebar_at(&bar, at.x, at.y)) {
    case TITLEBAR_TOP: return HTTOP;
    case TITLEBAR_TOP_LEFT: return HTTOPLEFT;
    case TITLEBAR_TOP_RIGHT: return HTTOPRIGHT;
    case TITLEBAR_MENU: return HTSYSMENU;
    /* The buttons, and a text that has a tip, are the window's own; the rest moves it. */
    case TITLEBAR_MOVES: return picture_tip_at(&our.picture, at.x, at.y) ? HTCLIENT : HTCAPTION;
    default: return HTCLIENT;
    }
}

/* Where the titlebar and its buttons are, for who asks Windows: screen readers and voice access
   name the buttons from the window's style, and without this find them nowhere. */
static void say_titlebar(TITLEBARINFOEX *info)
{
    static const struct { int place; button_name button; } PLACE[] = {
        { 2, BUTTON_MINIMISE }, { 3, BUTTON_MAXIMISE }, { 5, BUTTON_CLOSE }     /* Windows' order */
    };
    titlebar bar = bar_of(client_width());
    info->rcTitleBar = (RECT){ 0, 0, bar.width, titlebar_height(&bar) };
    MapWindowPoints(our.window, NULL, (POINT *)&info->rcTitleBar, 2);
    info->rgstate[0] = STATE_SYSTEM_FOCUSABLE;
    for (int i = 1; i <= CCHILDREN_TITLEBAR; i++) {
        info->rgstate[i] = STATE_SYSTEM_INVISIBLE;
        info->rgrect[i] = (RECT){ 0, 0, 0, 0 };
    }
    for (int i = 0; i < ARRAYSIZE(PLACE); i++) {
        if (!titlebar_has(&bar, PLACE[i].button))
            continue;
        box b = titlebar_button(&bar, PLACE[i].button);
        RECT r = { b.x, b.y, b.x + b.w, b.y + b.h };
        MapWindowPoints(our.window, NULL, (POINT *)&r, 2);
        info->rgrect[PLACE[i].place] = r;
        info->rgstate[PLACE[i].place] = our.pressed == PLACE[i].button ? STATE_SYSTEM_PRESSED : 0;
    }
}

/* Windows' window menu, under the icon, with what can be done now. */
static void window_menu(void)
{
    HMENU m = GetSystemMenu(our.window, FALSE);
    bool normal = !IsZoomed(our.window) && !IsIconic(our.window);
    EnableMenuItem(m, SC_RESTORE, MF_BYCOMMAND | (normal ? MF_GRAYED : MF_ENABLED));
    EnableMenuItem(m, SC_MOVE, MF_BYCOMMAND | (normal ? MF_ENABLED : MF_GRAYED));
    EnableMenuItem(m, SC_SIZE, MF_BYCOMMAND | (normal ? MF_ENABLED : MF_GRAYED));
    EnableMenuItem(m, SC_MINIMIZE, MF_BYCOMMAND | (IsIconic(our.window) ? MF_GRAYED : MF_ENABLED));
    EnableMenuItem(m, SC_MAXIMIZE, MF_BYCOMMAND | (our.view != VIEW_STRIP && !IsZoomed(our.window) ? MF_ENABLED : MF_GRAYED));
    POINT at = { 0, at_dpi(CAPTION) };
    ClientToScreen(our.window, &at);
    int chosen = TrackPopupMenu(m, TPM_RETURNCMD | TPM_LEFTBUTTON, at.x, at.y, 0, our.window, NULL);
    if (chosen)
        PostMessageW(our.window, WM_SYSCOMMAND, (WPARAM)chosen, 0);
}

static void press(button_name b)
{
    if (b == BUTTON_MINIMISE)
        PostMessageW(our.window, WM_SYSCOMMAND, SC_MINIMIZE, 0);
    if (b == BUTTON_MAXIMISE)
        PostMessageW(our.window, WM_SYSCOMMAND, IsZoomed(our.window) ? SC_RESTORE : SC_MAXIMIZE, 0);
    if (b == BUTTON_CLOSE)
        PostMessageW(our.window, WM_SYSCOMMAND, SC_CLOSE, 0);
}

static box head_box(int width)
{
    titlebar bar = bar_of(width);
    return titlebar_head(&bar);
}

static plot_wants plot_wanted(int width, int height)
{
    double now = seconds_now(), from = stretch_from(&our.time, now), to = stretch_to(&our.time, now);
    const past *p = &our.session.past;
    const day *d = NULL;
    bool asking;
    if (our.time.span > SPAN_UNITS) {
        d = session_day(&our.session, from, to, now);
        asking = d->waiting && (from < d->from || to > d->to + 2 * d->asked_step);
    } else {
        p = session_view(&our.session, from, to, now);
        asking = p == &our.session.back && our.session.coming.waiting && (from < p->whole || to > p->until);
    }
    return (plot_wants){ our.session.state, p, asking, &our.time, now, width, height, our.dpi, our.theme, measure,
                         NULL, &our.session.colours, d, session_absent(&our.session),
                         session_unheard(&our.session, now), head_box(width), caption_theme() };
}

static void lay_out(int width, int height)
{
    if (our.view == VIEW_STRIP) {
        strip_wants w = { our.session.state, &our.session.used, seconds_now(), width, height, our.dpi,
                          our.theme, measure, NULL, &our.session.colours, session_absent(&our.session),
                          session_unheard(&our.session, seconds_now()), head_box(width), caption_theme() };
        strip_layout(&our.picture, &w);
        our.plot = (box){ 0, 0, 0, 0 };
        return;
    }
    plot_wants w = plot_wanted(width, height);
    our.plot = our.view == VIEW_CHART ? chart_layout(&our.picture, &w) : lanes_layout(&our.picture, &w);
}

static void paint(void)
{
    PAINTSTRUCT ps;
    RECT r;
    HDC dc = BeginPaint(our.window, &ps);
    GetClientRect(our.window, &r);
    lay_out(r.right, r.bottom);
    /* Into a bitmap first, and over in one piece, so that it does not flicker. */
    HDC to = CreateCompatibleDC(dc);
    HBITMAP bitmap = r.right > 0 && r.bottom > 0 ? CreateCompatibleBitmap(dc, r.right, r.bottom) : NULL;
    if (to && bitmap) {
        int as_it_was = SaveDC(to);
        SelectObject(to, bitmap);
        SetBkMode(to, TRANSPARENT);
        for (size_t i = 0; i < our.picture.count; i++)
            paint_shape(to, &our.picture.shape[i]);
        paint_caption(to, r.right);
        BitBlt(dc, 0, 0, r.right, r.bottom, to, 0, 0, SRCCOPY);
        RestoreDC(to, as_it_was);
    }
    if (bitmap)
        DeleteObject(bitmap);
    if (to)
        DeleteDC(to);
    EndPaint(our.window, &ps);
    say_tip();                          /* what is under the mouse may have changed */
}

static void changed(void)
{
    InvalidateRect(our.window, NULL, FALSE);
}

/* ------------------------------------------------------------------ tips */

/* One tip, which goes with the mouse and is put there by hand: what it says changes from one
   pixel of a plot to the next, and from one second to the next. */
static TOOLINFOW the_tool(void)
{
    return (TOOLINFOW){ .cbSize = sizeof(TOOLINFOW), .uFlags = TTF_TRACK | TTF_ABSOLUTE, .hwnd = our.window,
                        .uId = 1, .lpszText = our.tip };
}

static void make_tips(void)
{
    our.tips = CreateWindowExW(WS_EX_TOPMOST, TOOLTIPS_CLASSW, NULL, WS_POPUP | TTS_NOPREFIX | TTS_ALWAYSTIP,
                               CW_USEDEFAULT, CW_USEDEFAULT, CW_USEDEFAULT, CW_USEDEFAULT,
                               our.window, NULL, GetModuleHandleW(NULL), NULL);
    TOOLINFOW tool = the_tool();
    SendMessageW(our.tips, TTM_ADDTOOLW, 0, (LPARAM)&tool);
    SendMessageW(our.tips, TTM_SETMAXTIPWIDTH, 0, MulDiv(480, our.dpi, 96));    /* with it, lines are broken */
}

/* Show what there is to say of the point under the mouse, beside it. */
static void say_tip(void)
{
    char text[1024] = "";
    wchar_t wide[ARRAYSIZE(our.tip)];
    if (our.mouse && !our.drags && our.session.state) {
        box b = our.plot;
        if (our.at.x >= b.x && our.at.x < b.x + b.w && our.at.y >= b.y && our.at.y < b.y + b.h) {
            plot_wants w = plot_wanted(0, 0);
            (our.view == VIEW_CHART ? chart_tip : lanes_tip)(text, sizeof text, &w, b, our.at.x, our.at.y);
        } else {
            const shape *s = picture_tip_at(&our.picture, our.at.x, our.at.y);
            snprintf(text, sizeof text, "%s", s ? s->tip : "");
        }
    }
    widen(text, wide, ARRAYSIZE(wide));
    TOOLINFOW tool = the_tool();
    if (!wide[0]) {
        if (our.tip[0])
            SendMessageW(our.tips, TTM_TRACKACTIVATE, FALSE, (LPARAM)&tool);
        our.tip[0] = 0;
        return;
    }
    bool out = our.tip[0] != 0;
    if (wcscmp(wide, our.tip) != 0) {
        wcscpy_s(our.tip, ARRAYSIZE(our.tip), wide);
        SendMessageW(our.tips, TTM_UPDATETIPTEXTW, 0, (LPARAM)&tool);
    }
    DWORD size = (DWORD)SendMessageW(our.tips, TTM_GETBUBBLESIZE, 0, (LPARAM)&tool);
    POINT at = our.at;
    ClientToScreen(our.window, &at);
    MONITORINFO m = { .cbSize = sizeof m };
    GetMonitorInfoW(MonitorFromPoint(at, MONITOR_DEFAULTTONEAREST), &m);
    int off = MulDiv(16, our.dpi, 96), x = at.x + off, y = at.y + off;
    if (x + LOWORD(size) > m.rcWork.right)
        x = at.x - off / 2 - LOWORD(size);
    if (y + HIWORD(size) > m.rcWork.bottom)
        y = at.y - off / 2 - HIWORD(size);
    SendMessageW(our.tips, TTM_TRACKPOSITION, 0, MAKELPARAM(x, y));
    if (!out)
        SendMessageW(our.tips, TTM_TRACKACTIVATE, TRUE, (LPARAM)&tool);
}

static void mouse_at(int x, int y)
{
    if (!our.mouse) {
        TRACKMOUSEEVENT t = { sizeof t, TME_LEAVE, our.window, 0 };
        our.mouse = TrackMouseEvent(&t);
    }
    if (our.drags && our.plot.w > 0 && x != our.at.x) {
        double now = seconds_now();
        stretch_move(&our.time, (double)(our.at.x - x) / our.plot.w, session_since(&our.session, now), now);
        changed();
    }
    our.at = (POINT){ x, y };
    say_tip();
}

static void mouse_gone(void)
{
    our.mouse = false;
    if (our.hot && !our.pressed) {
        our.hot = NO_BUTTON;
        changed();
    }
    say_tip();
}

/* Which of the titlebar's buttons is under the mouse, painted again when that changes. */
static void hover(int x, int y)
{
    button_name b = button_at(x, y);
    if (b != our.hot) {
        our.hot = b;
        changed();
    }
}

/* ------------------------------------------------------------------ the window */

/* A maximised window that covers its whole screen is taken for a full-screen one, and a taskbar
   that hides itself does not come up over it: two dots are left free on the edge that has one. */
static void leave_hidden_bars(RECT *client, const RECT *window)
{
    MONITORINFO m = { .cbSize = sizeof m };
    if (!GetMonitorInfoW(MonitorFromRect(window, MONITOR_DEFAULTTONEAREST), &m))
        return;
    for (UINT edge = ABE_LEFT; edge <= ABE_BOTTOM; edge++) {
        APPBARDATA bar = { .cbSize = sizeof bar, .uEdge = edge, .rc = m.rcMonitor };
        if (!SHAppBarMessage(ABM_GETAUTOHIDEBAREX, &bar))
            continue;
        if (edge == ABE_LEFT)
            client->left = max(client->left, m.rcMonitor.left + 2);
        if (edge == ABE_TOP)
            client->top = max(client->top, m.rcMonitor.top + 2);
        if (edge == ABE_RIGHT)
            client->right = min(client->right, m.rcMonitor.right - 2);
        if (edge == ABE_BOTTOM)
            client->bottom = min(client->bottom, m.rcMonitor.bottom - 2);
    }
}

static void send_to_warden(void *with, const char *message)
{
    (void)with;
    pipe_send(our.pipe, our.connection, message);
}

/* The same window with another view in it, where that view was last. */
static void show_view(view_name view)
{
    if (view == our.view)
        return;
    keep_place();
    our.view = view;
    our.plot = (box){ 0 };      /* the old view's: the tip would ask for the past by it */
    if (view == VIEW_STRIP)
        session_want_none(&our.session);
    our.time = (stretch){ .span = our.time.span };
    if (view != VIEW_CHART && our.time.span > SPAN_UNITS)
        our.time.span = SPAN_UNITS;         /* only the chart shows more */
    ShowWindow(our.window, SW_RESTORE);
    SetWindowLongW(our.window, GWL_STYLE, (LONG)(VIEW[view].style | WS_VISIBLE));
    take_place(SW_SHOWNORMAL);
    SetWindowPos(our.window, NULL, 0, 0, 0, 0, SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER);
    stay_on_top(read_setting(VIEW[view].section, L"on_top", VIEW[view].on_top) != 0);
    write_setting(L"window", L"view", view);
    changed();
}

/* The wheel and the keys, over a larger view: more or less time, and back and forth in it. */
static void scale_time(double by, int x)
{
    /* The view first: `plot_wanted` asks for the past, which the strip keeps none of (the
       review of 0.17.2, LO-7). */
    if (our.view == VIEW_STRIP)
        return;
    plot_wants w = plot_wanted(0, 0);
    stretch_scale(&our.time, by, our.view == VIEW_CHART ? SPAN_MOST : SPAN_UNITS, plot_time(&w, our.plot, x), w.now);
    changed();
}

static void move_time(double by)
{
    if (our.view == VIEW_STRIP)
        return;
    double now = seconds_now();
    stretch_move(&our.time, by, session_since(&our.session, now), now);
    changed();
}

/* To the same time on another day. */
static void move_days(int days)
{
    move_time(days * 86400.0 / our.time.span);
}

/* The whole day in the stacked chart, or from there the ten minutes it begins with. */
static void show_day(void)
{
    bool is = our.view == VIEW_CHART && our.time.span == DAY_MOST;
    show_view(VIEW_CHART);
    stretch_show(&our.time, is ? SPAN_FIRST : DAY_MOST, seconds_now());
    changed();
}

static void back_to_now(void)
{
    our.time.still = false;
    changed();
}

static void key(WPARAM k)
{
    int middle = our.plot.x + our.plot.w / 2;
    switch (k) {
    case 'T': stay_on_top(!our.on_top); break;
    case 'D': show_day(); break;
    case '1': case '2': case '3': show_view((view_name)(k - '1')); break;
    case VK_OEM_PLUS: case VK_ADD: case VK_UP: scale_time(1 / 1.5, middle); break;
    case VK_OEM_MINUS: case VK_SUBTRACT: case VK_DOWN: scale_time(1.5, middle); break;
    case VK_LEFT: move_time(-0.25); break;
    case VK_RIGHT: move_time(0.25); break;
    case VK_PRIOR: move_days(-1); break;
    case VK_NEXT: move_days(1); break;
    case VK_HOME: case VK_END: back_to_now(); break;
    }
}

static void wheel(int turned, bool along, int screen_x, int screen_y)
{
    POINT at = { screen_x, screen_y };
    ScreenToClient(our.window, &at);
    our.wheel += turned;
    for (; our.wheel >= WHEEL_DELTA; our.wheel -= WHEEL_DELTA)
        along ? move_time(-0.1) : scale_time(1 / 1.25, at.x);
    for (; our.wheel <= -WHEEL_DELTA; our.wheel += WHEEL_DELTA)
        along ? move_time(0.1) : scale_time(1.25, at.x);
}

/* What kept the machine busy, at the top of the menu: the owner asked by a right click on a lane
   the brake held back (2026-12-29). Nothing happens when one of these is chosen. */
static void append_causes(HMENU m)
{
    causes_line line[CAUSES_LINES];
    int n = causes_say(&our.session.causes, seconds_now(), line);
    for (int i = 0; i < n; i++) {
        char text[2 * sizeof line->what + sizeof line->much + 2];
        wchar_t wide[ARRAYSIZE(text)];
        size_t to = 0;
        for (const char *c = line[i].what; *c; c++) {
            if (*c == '&')          /* else it would underline the next letter */
                text[to++] = '&';
            text[to++] = *c;
        }
        snprintf(text + to, sizeof text - to, "%s%s", line[i].much[0] ? "\t" : "", line[i].much);
        widen(text, wide, ARRAYSIZE(wide));
        AppendMenuW(m, MF_STRING, 0, wide);
        if (!i)
            AppendMenuW(m, MF_SEPARATOR, 0, NULL);
    }
    if (n > 1)
        AppendMenuW(m, MF_SEPARATOR, 0, NULL);
}

static void menu(int x, int y, bool why)
{
    if (x == -1 && y == -1) {           /* by the keyboard */
        POINT at = { 0, 0 };
        ClientToScreen(our.window, &at);
        x = at.x;
        y = at.y;
    }
    HMENU m = CreatePopupMenu();
    if (why)
        append_causes(m);
    for (int i = 0; i < VIEWS; i++)
        AppendMenuW(m, MF_STRING, MENU_VIEW + (UINT)i, VIEW[i].says);
    CheckMenuRadioItem(m, MENU_VIEW, MENU_VIEW + VIEWS - 1, MENU_VIEW + (UINT)our.view, MF_BYCOMMAND);
    AppendMenuW(m, MF_STRING | (our.view == VIEW_CHART && our.time.span == DAY_MOST ? MF_CHECKED : MF_UNCHECKED),
                MENU_DAY, L"A &whole day, by project\tD");
    AppendMenuW(m, MF_SEPARATOR, 0, NULL);
    if (our.view != VIEW_STRIP) {
        AppendMenuW(m, MF_STRING, MENU_BACK, L"A day &back\tPage Up");
        AppendMenuW(m, MF_STRING | (our.time.still ? MF_ENABLED : MF_GRAYED), MENU_ON, L"A day &on\tPage Down");
        AppendMenuW(m, MF_STRING | (our.time.still ? MF_ENABLED : MF_GRAYED), MENU_NOW, L"Back to &now\tHome");
    }
    AppendMenuW(m, MF_STRING | (our.on_top ? MF_CHECKED : MF_UNCHECKED), MENU_TOP, L"Stay on &top\tT");
    AppendMenuW(m, MF_SEPARATOR, 0, NULL);
    AppendMenuW(m, MF_STRING, MENU_CLOSE, L"&Close");
    int chosen = TrackPopupMenu(m, TPM_RETURNCMD | TPM_RIGHTBUTTON, x, y, 0, our.window, NULL);
    DestroyMenu(m);
    if (chosen == MENU_TOP)
        stay_on_top(!our.on_top);
    if (chosen == MENU_BACK || chosen == MENU_ON)
        move_days(chosen == MENU_ON ? 1 : -1);
    if (chosen == MENU_NOW)
        back_to_now();
    if (chosen == MENU_DAY)
        show_day();
    if (chosen >= MENU_VIEW && chosen < MENU_VIEW + VIEWS)
        show_view((view_name)(chosen - MENU_VIEW));
    if (chosen == MENU_CLOSE)
        PostMessageW(our.window, WM_CLOSE, 0, 0);
}

/* Whether a point of the window is on a lane the brake held back: when, and how exact that is. */
static bool braked_at(POINT at, double *when, double *about)
{
    box b = our.plot;
    *when = seconds_now();
    *about = 0;
    if (!our.session.state)
        return false;
    if (our.view == VIEW_STRIP) {
        for (size_t i = 0; i < our.picture.count; i++) {
            const shape *s = &our.picture.shape[i];
            if (s->kind == SHAPE_DOTS && at.x >= s->at.x && at.x < s->at.x + s->at.w && at.y >= s->at.y && at.y < s->at.y + s->at.h)
                return true;
        }
        return false;
    }
    if (at.x < b.x || at.x >= b.x + b.w || at.y < b.y || at.y >= b.y + b.h)
        return false;
    plot_wants w = plot_wanted(0, 0);
    *when = plot_time(&w, b, at.x);
    return our.view == VIEW_CHART ? chart_braked(&w, b, at.x, about) : lanes_braked(&w, b, at.x, at.y, about);
}

/* A right click: on a lane the brake held back, the menu waits a moment for what kept the machine
   busy then, and has it at its top. */
static void menu_asked(int x, int y)
{
    POINT at = { x, y };
    double when, about;
    ScreenToClient(our.window, &at);
    if (our.menu_waits)
        return;
    if ((x == -1 && y == -1) || !braked_at(at, &when, &about) || !session_ask_causes(&our.session, when, about, seconds_now())) {
        menu(x, y, false);
        return;
    }
    our.menu_waits = true;
    our.menu_at = (POINT){ x, y };
    SetTimer(our.window, ANSWER, ANSWER_WAIT, NULL);
}

static void menu_answered(void)
{
    if (!our.menu_waits)
        return;
    our.menu_waits = false;
    KillTimer(our.window, ANSWER);
    menu(our.menu_at.x, our.menu_at.y, true);
}

static LRESULT CALLBACK on_message(HWND window, UINT message, WPARAM w, LPARAM l)
{
    switch (message) {
    case WM_CREATE:
        our.window = window;
        our.dpi = (int)GetDpiForWindow(window);
        our.measure = CreateCompatibleDC(NULL);
        choose_theme();
        make_fonts();
        make_tips();
        SetTimer(window, TICK, 1000, NULL);
        return 0;
    case WM_PIPE_OPENED:
        our.connection = (unsigned)w;
        session_opened(&our.session, seconds_now());
        changed();
        return 0;
    case WM_PIPE_MESSAGE:
        if (session_message(&our.session, (const char *)l, (size_t)w, seconds_now()))
            changed();
        free((void *)l);
        if (our.menu_waits && !our.session.causes.waiting)
            PostMessageW(window, WM_ANSWERED, 0, 0);    /* the menu has a loop of its own */
        return 0;
    case WM_ANSWERED:
        menu_answered();
        return 0;
    case WM_PIPE_LOST:
        our.connection = 0;
        session_lost(&our.session);
        changed();
        return 0;
    case WM_TIMER:
        if (w == ANSWER) {
            menu_answered();            /* with no answer: it says so */
            return 0;
        }
        session_tick(&our.session, seconds_now());
        changed();
        return 0;
    case WM_PAINT:
        paint();
        return 0;
    case WM_ERASEBKGND:
        return 1;                       /* the picture has a ground of its own */
    case WM_NCCALCSIZE:
        /* The client area takes in Windows' titlebar and the frame above it, and keeps the
           frame at the sides and below. Maximised, the frame above is off the screen. With `w`
           the rectangle is the first of three; without it, the only one, as at the start. */
        {
            RECT *client = w ? &((NCCALCSIZE_PARAMS *)l)->rgrc[0] : (RECT *)l;
            RECT whole = *client;
            LRESULT r = DefWindowProcW(window, message, w, l);
            client->top = whole.top;
            if (IsZoomed(window)) {
                client->top += frame_thickness();
                leave_hidden_bars(client, &whole);
            }
            return r;
        }
    case WM_NCHITTEST: {
        LRESULT hit = DefWindowProcW(window, message, w, l);
        if (hit != HTCLIENT)
            return hit;
        POINT at = { GET_X_LPARAM(l), GET_Y_LPARAM(l) };
        ScreenToClient(window, &at);
        return caption_hit(at);
    }
    case WM_GETTITLEBARINFOEX:
        if (!l)
            return 0;
        say_titlebar((TITLEBARINFOEX *)l);
        return 1;                       /* as Windows does: with 0, UI Automation goes by a guess */
    case WM_NCLBUTTONDOWN:
        if (w == HTSYSMENU) {
            window_menu();
            return 0;
        }
        break;
    case WM_NCLBUTTONDBLCLK:
        if (w == HTSYSMENU)
            return 0;                   /* Windows would close the window */
        break;
    case WM_ACTIVATE:
        our.active = LOWORD(w) != WA_INACTIVE;
        changed();
        break;
    case WM_SIZE:
        changed();
        return 0;
    case WM_GETMINMAXINFO: {
        SIZE least = outer_size(our.view, VIEW[our.view].least_width, VIEW[our.view].least_height, GetDpiForWindow(window));
        ((MINMAXINFO *)l)->ptMinTrackSize = (POINT){ least.cx, least.cy };
        return 0;
    }
    case WM_DPICHANGED: {
        const RECT *r = (const RECT *)l;
        our.dpi = HIWORD(w);
        make_fonts();
        /* The tip's widest line is in dots, and so the DPI's (the review of 0.17.2, LO-9). */
        SendMessageW(our.tips, TTM_SETMAXTIPWIDTH, 0, MulDiv(480, our.dpi, 96));
        /* A place that is being taken has its size for this screen: scaled here too, the window
           would grow at every start (the review of 0.21.2, LK-2). */
        SetWindowPos(window, NULL, r->left, r->top, r->right - r->left, r->bottom - r->top,
                     SWP_NOZORDER | SWP_NOACTIVATE | (our.placing ? SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED : 0));
        return 0;
    }
    case WM_SETTINGCHANGE:
    case WM_SYSCOLORCHANGE:
    case WM_DWMCOLORIZATIONCOLORCHANGED:
        choose_theme();
        changed();
        return 0;
    case WM_MOUSEMOVE:
        hover(GET_X_LPARAM(l), GET_Y_LPARAM(l));
        mouse_at(GET_X_LPARAM(l), GET_Y_LPARAM(l));
        return 0;
    case WM_MOUSELEAVE:
        mouse_gone();
        return 0;
    case WM_LBUTTONDOWN:
        if ((our.pressed = button_at(GET_X_LPARAM(l), GET_Y_LPARAM(l))) != NO_BUTTON) {
            SetCapture(window);
            changed();
        } else if (our.view != VIEW_STRIP) {
            our.drags = true;
            SetCapture(window);
            mouse_at(GET_X_LPARAM(l), GET_Y_LPARAM(l));
        }
        return 0;
    case WM_LBUTTONUP:
        if (our.pressed) {
            /* A button acts when the mouse is let go over it, as Windows' own. */
            button_name was = our.pressed, now = button_at(GET_X_LPARAM(l), GET_Y_LPARAM(l));
            our.pressed = NO_BUTTON;
            ReleaseCapture();
            changed();
            if (now == was)
                press(was);
        }
        if (our.drags)
            ReleaseCapture();
        return 0;
    case WM_CAPTURECHANGED:
        our.drags = false;
        if (our.pressed) {
            our.pressed = NO_BUTTON;
            changed();
        }
        return 0;
    case WM_MOUSEWHEEL:
        wheel(GET_WHEEL_DELTA_WPARAM(w), GET_KEYSTATE_WPARAM(w) & MK_SHIFT, GET_X_LPARAM(l), GET_Y_LPARAM(l));
        return 0;
    case WM_MOUSEHWHEEL:
        wheel(-GET_WHEEL_DELTA_WPARAM(w), true, GET_X_LPARAM(l), GET_Y_LPARAM(l));
        return 0;
    case WM_CONTEXTMENU:
        menu_asked(GET_X_LPARAM(l), GET_Y_LPARAM(l));
        return 0;
    case WM_KEYDOWN:
        key(w);
        return 0;
    case WM_ENDSESSION:
        /* At logoff no WM_DESTROY may come: the place is kept now (the review of 0.17.2, LO-9). */
        if (w)
            keep_place();
        return 0;
    case WM_DESTROY:
        keep_place();
        KillTimer(window, TICK);
        pipe_stop(our.pipe);
        our.pipe = NULL;
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(window, message, w, l);
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE before, PWSTR line, int show)
{
    const wchar_t *pipe = NULL;
    int count = 0;
    (void)before;
    (void)line;
    /* `--pipe NAME`: a Warden of a trial. The words stay allocated as long as the program runs. */
    wchar_t **word = CommandLineToArgvW(GetCommandLineW(), &count);
    our.asked_light = -1;
    json_no_memory = no_memory;
    for (int i = 1; word && i < count; i++) {
        if (wcscmp(word[i], L"--pipe") == 0 && i + 1 < count)
            pipe = word[++i];
        else if (wcscmp(word[i], L"--light") == 0)
            our.asked_light = 1;
        else if (wcscmp(word[i], L"--dark") == 0)
            our.asked_light = 0;
    }

    INITCOMMONCONTROLSEX controls = { sizeof controls, ICC_WIN95_CLASSES };
    InitCommonControlsEx(&controls);
    session_begin(&our.session, send_to_warden, NULL);
    find_settings();
    our.time.span = SPAN_FIRST;
    int view = read_setting(L"window", L"view", VIEW_STRIP);
    our.view = view > 0 && view < VIEWS ? (view_name)view : VIEW_STRIP;

    WNDCLASSEXW class = { .cbSize = sizeof class, .style = CS_HREDRAW | CS_VREDRAW, .lpfnWndProc = on_message,
                          .hInstance = instance, .hCursor = LoadCursorW(NULL, IDC_ARROW),
                          .hIcon = LoadImageW(instance, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXICON),
                                              GetSystemMetrics(SM_CYICON), LR_DEFAULTCOLOR),
                          .hIconSm = LoadImageW(instance, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON),
                                                GetSystemMetrics(SM_CYSMICON), LR_DEFAULTCOLOR),
                          .lpszClassName = L"Lookout" };    /* the icon of lookout.rc, written by icon.py */
    SIZE size = outer_size(our.view, VIEW[our.view].width, VIEW[our.view].height, GetDpiForSystem());
    if (!RegisterClassExW(&class)
        || !CreateWindowExW(0, class.lpszClassName, L"Lookout", VIEW[our.view].style, CW_USEDEFAULT, CW_USEDEFAULT,
                            size.cx, size.cy, NULL, NULL, instance, NULL))
        return 1;
    take_place(show);
    stay_on_top(read_setting(VIEW[our.view].section, L"on_top", VIEW[our.view].on_top) != 0);     /* after it: set before, it is lost there */
    our.pipe = pipe_start(our.window, pipe);
    if (!our.pipe) {
        MessageBoxW(our.window, L"Lookout could not start the thread that reads Warden's pipe.", L"Lookout", MB_ICONERROR);
        return 1;
    }

    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) {
        TranslateMessage(&m);
        DispatchMessageW(&m);
    }
    session_lost(&our.session);
    past_free(&our.session.past);
    past_free(&our.session.back);
    past_free(&our.session.coming);
    picture_free(&our.picture);
    drop_fonts();
    if (our.icon)
        DestroyIcon(our.icon);
    DeleteDC(our.measure);
    return 0;
}
