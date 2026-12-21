/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright 2026 Jeff DaSilva
 * Original client of the staged GNU Make public SDK. */
#include <gnumake.h>
#include <string.h>

#ifndef RMAKE_SDK_REFRESH_SUFFIX
#define RMAKE_SDK_REFRESH_SUFFIX ""
#endif

int plugin_is_GPL_compatible = 1;

static char *echo_value(const char *name, unsigned int argc, char **argv)
{
    (void) name;
    (void) argc;
    char *prefix = gmk_expand("$(SDK_PREFIX)");
    size_t prefix_size = strlen(prefix);
    static const char suffix[] = RMAKE_SDK_REFRESH_SUFFIX;
    size_t value_size = strlen(argv[0]);
    char *result = gmk_alloc((unsigned int) (prefix_size + value_size + sizeof suffix));
    memcpy(result, prefix, prefix_size);
    memcpy(result + prefix_size, argv[0], value_size);
    memcpy(result + prefix_size + value_size, suffix, sizeof suffix);
    gmk_free(prefix);
    return result;
}

int sdk_probe_gmk_setup(const gmk_floc *location)
{
    (void) location;
    gmk_add_function("sdk_echo", echo_value, 1, 1, GMK_FUNC_DEFAULT);
    return 1;
}
