# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

prefix := ../stage/usr

check: check.o $(prefix)/lib/libz.a
	@printf 'link %s\n' '$@'
	$(CC) $(LDFLAGS) -o $@ $^

check.o: check.c
	@printf 'compile %s\n' '$@'
	$(CC) $(CFLAGS) -I$(prefix)/include -MMD -MF check.d -MT $@ -c $< -o $@

# Only the compiler's dependency list tells Make about installed headers.
-include check.d
