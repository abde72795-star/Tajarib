/* Shinpo OS — compact battery capsule for the SM-B310E status bar.
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#ifndef SHINPO_BATTERY_H
#define SHINPO_BATTERY_H

/* Draws a static 22 x 9 capsule (including its terminal) using the native
 * B310E OS framebuffer primitives. pct is -1 when unknown; charge is CHARGE_*.
 * The caller owns the surrounding status-bar layout and text label. */
void shinpo_draw_battery(int x, int y, int pct, int charge);

#endif
