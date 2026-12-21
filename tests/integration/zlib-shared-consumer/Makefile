# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

prefix := ../stage/usr

check: check.o $(prefix)/lib/libz.so
	@printf 'link %s\n' '$@'
	$(CC) $(LDFLAGS) -o $@ $< -L$(prefix)/lib -Wl,-rpath,'$$ORIGIN/../stage/usr/lib' -lz -ldl

check.o: check.c
	@printf 'compile %s\n' '$@'
	$(CC) $(CFLAGS) -I$(prefix)/include -MMD -MF check.d -MT $@ -c $< -o $@

# Only the compiler's dependency list tells Make about installed headers.
-include check.d
