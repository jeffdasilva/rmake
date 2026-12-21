# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
CC := /usr/bin/cc

.PHONY: all
all: sdk_probe.so

sdk_probe.so: sdk_probe.o
	@printf '%s\n' 'link sdk_probe.so'
	@$(CC) -shared -Wl,--build-id=none -o $@ $<

sdk_probe.o: sdk_probe.c
	@printf '%s\n' 'compile sdk_probe.o'
	@$(CC) -fPIC -O1 -g0 -Wall -Wextra -Werror -MMD -MP -I../stage/usr/local/include -c -o $@ $<

-include sdk_probe.d
