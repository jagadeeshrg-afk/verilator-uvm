/*
 * LD_PRELOAD shim for Xvfb without root: Xvfb compiles its keymap by running
 * "/usr/bin/xkbcomp" through execl("/bin/sh", "sh", "-c", CMD, NULL), and
 * xkbcomp is not installed in /usr/bin here.  Rewrite that path in CMD to
 * $XKBCOMP_BIN.  Everything else passes through unchanged.
 */
#define _GNU_SOURCE
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SYS_XKBCOMP "/usr/bin/xkbcomp"

int execl(const char *path, const char *arg, ...)
{
    const char *argv[256];
    char *fixed = NULL;
    const char *bin = getenv("XKBCOMP_BIN");
    int n = 0, i;
    va_list ap;

    argv[n++] = arg;
    va_start(ap, arg);
    while (n < 255 && (argv[n] = va_arg(ap, const char *)) != NULL) n++;
    va_end(ap);
    argv[n] = NULL;

    for (i = 1; bin && *bin && i < n && !fixed; i++) {
        const char *hit = strstr(argv[i], SYS_XKBCOMP);
        if (hit) {
            size_t pre = (size_t)(hit - argv[i]);
            fixed = malloc(strlen(argv[i]) + strlen(bin) + 1);
            if (!fixed) break;
            memcpy(fixed, argv[i], pre);
            strcpy(fixed + pre, bin);
            strcat(fixed, hit + strlen(SYS_XKBCOMP));
            argv[i] = fixed;
        }
    }

    return execv(path, (char *const *)argv);
}
