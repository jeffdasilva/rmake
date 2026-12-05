/* SPDX-License-Identifier: GPL-3.0-or-later
 * Original probe for a single-byte libc signal diagnostic.
 */
#define _POSIX_C_SOURCE 200809L
#include <libintl.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>

int plugin_is_GPL_compatible;

int signal_locale_gmk_setup(const void *location)
{
    (void)location;
    if (!bindtextdomain("libc", "./signal-catalog") ||
        !bind_textdomain_codeset("libc", "ISO-8859-1"))
        return 0;

    const char *name = strsignal(SIGTERM);
    FILE *seen = fopen("seen", "a");
    if (!name || !seen)
        return 0;
    int written = fprintf(seen, "signal=[%s]\n", name);
    int closed = fclose(seen);
    return written >= 0 && closed == 0 ? -1 : 0;
}
