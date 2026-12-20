#include "titlebar.h"

static int scaled(const titlebar *t, int length)
{
    return (length * t->dpi + 48) / 96;
}

static int buttons(const titlebar *t)
{
    return t->maximises ? 3 : 2;
}

int titlebar_height(const titlebar *t)
{
    return scaled(t, CAPTION);
}

box titlebar_head(const titlebar *t)
{
    int left = scaled(t, BEFORE_ICON) + t->icon + scaled(t, 8);
    int right = t->width - buttons(t) * scaled(t, BUTTON) - scaled(t, 8);
    return (box){ left, 0, right > left ? right - left : 0, titlebar_height(t) };
}

bool titlebar_has(const titlebar *t, button_name b)
{
    return b != NO_BUTTON && (b != BUTTON_MAXIMISE || t->maximises);
}

box titlebar_button(const titlebar *t, button_name b)
{
    int wide = scaled(t, BUTTON), from_right = b == BUTTON_CLOSE ? 1 : b == BUTTON_MAXIMISE ? 2 : buttons(t);
    return (box){ t->width - from_right * wide, 0, wide, titlebar_height(t) };
}

button_name titlebar_button_at(const titlebar *t, int x, int y)
{
    if (y < 0 || y >= titlebar_height(t))
        return NO_BUTTON;
    for (button_name b = BUTTON_MINIMISE; b <= BUTTON_CLOSE; b++) {
        box at = titlebar_button(t, b);
        if (titlebar_has(t, b) && x >= at.x && x < at.x + at.w)
            return b;
    }
    return NO_BUTTON;
}

titlebar_part titlebar_at(const titlebar *t, int x, int y)
{
    if (y >= titlebar_height(t))
        return TITLEBAR_BELOW;
    if (y < t->edge && !t->zoomed) {
        /* Windows' corners reach half as far again as the frame is thick into the client area:
           measured at the bottom, 16 dots beside a frame of 11, at 144 an inch. */
        int corner = t->edge * 3 / 2;
        return x < corner ? TITLEBAR_TOP_LEFT : x >= t->width - corner ? TITLEBAR_TOP_RIGHT : TITLEBAR_TOP;
    }
    if (x < scaled(t, BEFORE_ICON) + t->icon + scaled(t, 4))
        return TITLEBAR_MENU;
    return titlebar_button_at(t, x, y) ? TITLEBAR_BUTTON : TITLEBAR_MOVES;
}
