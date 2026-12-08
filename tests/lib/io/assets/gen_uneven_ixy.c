/* Generate funcgen_uneven_v6.sac and funcgen_ixy_v6.sac with SAC's sacio.
 *
 * x = 10.0f + 0.01f * i, y = sinf(pi * x) in float32, i = 0..999.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <sacio.h>

#define NPTS 1000

static void check(int nerr, const char *what) {
    if (nerr != 0) {
        fprintf(stderr, "%s failed: nerr=%d\n", what, nerr);
        exit(1);
    }
}

static void write_uneven(char *name, float *x, float *y) {
    int n = NPTS, nerr = 0;
    newhdr();
    wsac2(name, y, &n, x, &nerr, strlen(name));
    check(nerr, name);
}

static void write_ixy(char *name, float *x, float *y) {
    int n = NPTS, nerr = 0, leven = FALSE;
    newhdr();
    setnhv("npts", &n, &nerr, strlen("npts"));
    setlhv("leven", &leven, &nerr, strlen("leven"));
    setfhv("b", &x[0], &nerr, strlen("b"));
    setfhv("e", &x[NPTS - 1], &nerr, strlen("e"));
    setihv("iftype", "ixy", &nerr, strlen("iftype"), strlen("ixy"));
    check(nerr, "header");
    wsac0(name, x, y, &nerr, strlen(name));
    check(nerr, name);
}

int main(void) {
    static float x[NPTS], y[NPTS];
    const float pi = (float)M_PI;

    for (int i = 0; i < NPTS; i++) {
        x[i] = 10.0f + 0.01f * (float)i;
        y[i] = sinf(pi * x[i]);
    }

    write_uneven("funcgen_uneven_v6.sac", x, y);
    write_ixy("funcgen_ixy_v6.sac", x, y);
    return 0;
}
