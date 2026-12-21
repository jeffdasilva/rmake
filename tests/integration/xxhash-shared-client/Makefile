# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

.PHONY: check
check: client
	./client ../stage/usr/lib/libxxhash.so.0.8.3

client: check.c ../stage/usr/include/xxhash.h ../stage/usr/lib/libxxhash.so
	$(CC) $(CFLAGS) $(LDFLAGS) -I../stage/usr/include check.c -L../stage/usr/lib \
		-Wl,-rpath,'$$ORIGIN/../stage/usr/lib' -lxxhash -ldl -o $@
