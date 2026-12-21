/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright 2026 Jeff DaSilva */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>

void *dlopen(const char *file, int mode)
{
    void *(*open_object)(const char *, int) = dlsym(RTLD_NEXT, "dlopen");

    if (!open_object)
        abort();
    /* Fail only the loader's global handle, with a real libc error. */
    if (!file && getenv("RMAKE_NLS_FAIL_GLOBAL_LOOKUP"))
        file = "absent_nls.so";
    return open_object(file, mode);
}
