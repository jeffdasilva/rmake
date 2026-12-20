// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

static int library_is_staged(void)
{
    Dl_info info;
    void *version = dlsym(RTLD_DEFAULT, "zlibVersion");
    if (version == NULL || dladdr(version, &info) == 0 || info.dli_fname == NULL)
        return 0;

    char *loaded = realpath(info.dli_fname, NULL);
    char *staged = realpath("stage/usr/lib/libz.so.1", NULL);
    int matches = loaded != NULL && staged != NULL && strcmp(loaded, staged) == 0;
    free(loaded);
    free(staged);
    return matches;
}

int main(void)
{
    if (!library_is_staged()) {
        fputs("shared zlib did not resolve inside the staged prefix\n", stderr);
        return 1;
    }

    static const Bytef text[] = "123456789";
    printf("header=%s\nshared=%s\nstaged=yes\ncrc32=%08lx\n",
           ZLIB_VERSION, zlibVersion(), (unsigned long)crc32(0, text, sizeof(text) - 1));
    return 0;
}
