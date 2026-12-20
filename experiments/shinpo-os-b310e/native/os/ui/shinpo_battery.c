/* Shinpo OS — One UI 7-inspired battery capsule, native RGB565 drawing.
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include "os/drivers.h"
#include "os/ui.h"
#include "shinpo_battery.h"

#define SHINPO_BAT_OUTLINE RGB(177, 166, 204)
#define SHINPO_BAT_EMPTY   RGB(39, 34, 54)
#define SHINPO_BAT_FILL    RGB(157, 105, 255)
#define SHINPO_BAT_CHARGE  RGB(104, 220, 155)
#define SHINPO_BAT_WARN    RGB(245, 180, 72)
#define SHINPO_BAT_CRIT    RGB(238, 77, 91)
#define SHINPO_BAT_BOLT    RGB(255, 255, 255)

void shinpo_draw_battery(int x, int y, int pct, int charge)
{
    int fill, color;

    /* Clamp invalid readings for drawing only; battery_percent() remains the
     * single source of truth and its -1 unknown state stays visibly empty. */
    if (pct > 100)
        pct = 100;
    if (pct < 0)
        pct = 0;

    color = charge == CHARGE_CHARGING || charge == CHARGE_DONE
          ? SHINPO_BAT_CHARGE
          : pct <= 10 ? SHINPO_BAT_CRIT
          : pct <= 20 ? SHINPO_BAT_WARN
          : SHINPO_BAT_FILL;

    /* 19 x 9 rounded body + 2 x 3 terminal: 22 x 9 overall. */
    gfx_round(x, y, 19, 9, 4, SHINPO_BAT_OUTLINE);
    gfx_round(x + 1, y + 1, 17, 7, 3, SHINPO_BAT_EMPTY);
    gfx_fill(x + 19, y + 3, 2, 3, SHINPO_BAT_OUTLINE);

    fill = (15 * pct + 99) / 100;
    if (charge == CHARGE_DONE)
        fill = 15;
    if (fill > 0)
        gfx_round(x + 2, y + 2, fill, 5, 2, (uint16_t)color);

    /* A tiny fixed lightning mark while charging; no animation or timer. */
    if (charge == CHARGE_CHARGING) {
        gfx_fill(x + 10, y + 2, 2, 2, SHINPO_BAT_BOLT);
        gfx_fill(x + 9, y + 4, 2, 1, SHINPO_BAT_BOLT);
        gfx_fill(x + 8, y + 5, 2, 2, SHINPO_BAT_BOLT);
    }
}
