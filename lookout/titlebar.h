/* Where the parts of Lookout's titlebar are, and what a point in it does (topics/lookout.md
   section 3c). `window.c` paints it and answers Windows by it. No window, no Windows header. */

#ifndef LOOKOUT_TITLEBAR_H
#define LOOKOUT_TITLEBAR_H

#include "picture.h"

#include <stdbool.h>

/* At 96 dots an inch: */
#define CAPTION 32              /* its height */
#define BUTTON 36               /* a button's width, where Windows' are 46 */
#define BEFORE_ICON 8           /* the strip's own margin */

typedef enum { NO_BUTTON, BUTTON_MINIMISE, BUTTON_MAXIMISE, BUTTON_CLOSE } button_name;

typedef struct {
    int width, dpi;             /* the client area's */
    int icon;                   /* the small icon's side */
    int edge;                   /* how thick Windows' frame is, which resizes */
    bool maximises;             /* it has the button: the strip has none */
    bool zoomed;                /* it is maximised */
} titlebar;

typedef enum { TITLEBAR_BELOW, TITLEBAR_MOVES, TITLEBAR_MENU, TITLEBAR_BUTTON,
               TITLEBAR_TOP, TITLEBAR_TOP_LEFT, TITLEBAR_TOP_RIGHT } titlebar_part;

int titlebar_height(const titlebar *t);
/* The view's top line: between the icon and the buttons. */
box titlebar_head(const titlebar *t);
bool titlebar_has(const titlebar *t, button_name b);
/* From the right: close, maximise, minimise. */
box titlebar_button(const titlebar *t, button_name b);
button_name titlebar_button_at(const titlebar *t, int x, int y);
/* What a point of the client area is. The top edge resizes as the bottom one does, over as many
   dots, also above the buttons (the owner, 2026-12-20). */
titlebar_part titlebar_at(const titlebar *t, int x, int y);

#endif
