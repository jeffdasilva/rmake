/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright 2026 Jeff DaSilva
 * Original client of the staged xxHash shared SDK. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <xxhash.h>

int main(int argc, char **argv)
{
    Dl_info library;
    char loaded[PATH_MAX];
    char staged[PATH_MAX];

    if (argc != 2 || !dladdr((const void *)XXH_versionNumber, &library)
        || !realpath(library.dli_fname, loaded) || !realpath(argv[1], staged)
        || strcmp(loaded, staged) != 0) {
        return 1;
    }

    const char *name = strrchr(library.dli_fname, '/');
    if (name == NULL || strcmp(name + 1, "libxxhash.so.0") != 0) {
        return 1;
    }

    printf("xxHash shared SDK %u %u %08x\n", XXH_VERSION_NUMBER,
           XXH_versionNumber(), (unsigned int)XXH32("", 0, 0));
    return 0;
}
