#ifndef SH1_KEYS_H
#define SH1_KEYS_H
/* Verbatim copy of the LiveKey enum inside fog_poc.c.
 * Kept in sync manually — the JNI layer needs the numeric values to
 * inject UI events into the engine. If fog_poc.c's enum changes,
 * update this copy. */
typedef enum {
    K_NONE = 0, K_ESC, K_QUIT, K_SPACE, K_R, K_F, K_P, K_S, K_N,
    K_LEFT, K_RIGHT, K_PLUS, K_MINUS, K_M, K_B,
    K_W, K_L,     /* v8: W = weather cycle (snow/rain/off), L = lightning */
    K_D,          /* v15: D = ordered dither toggle (default ON — hardware) */
    K_TAB, K_UP, K_DOWN, K_ENTER, K_LBRK, K_RBRK, K_COMMA, K_PERIOD,
    K_H, K_D0, K_D1, K_D2, K_D3, K_D4, K_D5, K_D6, K_D7, K_D8, K_D9,
    /* v9: the world-mode selection set (ALL 21 presets + authentic pairs) */
    /* v23: the R2 (self) view — the view button + the feature toggle */
    K_VIEW, K_R2TOGGLE,
    /* v49 (task 3): the runtime USER LIGHT — camera-like movement + aim
     * (W89-i2 sync: this copy had missed the v49 tail; the W140 audit
     * found the same class again on the W95 tail — the entries are
     * APPEND-ONLY so no existing value ever shifted; zero behavior drift,
     * pure copy hygiene — the header's own 'kept in sync manually' rule) */
    K_LFWD, K_LBACK, K_LLEFT, K_LRIGHT, K_LUP, K_LDOWN,
    K_LPITUP, K_LPITDN, K_LYAWL, K_LYAWR,
    K_X,          /* W95: the ambient bed audio mute toggle */
    K_Z           /* W95-P4b: the cutscene mode toggle (Z arms/disarms the
                   * DMS cutscene player on the current room — the same arm
                   * path as --cutscene; C is taken by K_LDOWN) */
} LiveKey;

#endif /* SH1_KEYS_H */
