// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

#include <stdio.h>
#include <zlib.h>

int main(void)
{
    static const Bytef text[] = "123456789";
    printf("header=%s\narchive=%s\ncrc32=%08lx\n",
           ZLIB_VERSION, zlibVersion(), (unsigned long)crc32(0, text, sizeof(text) - 1));
    return 0;
}
