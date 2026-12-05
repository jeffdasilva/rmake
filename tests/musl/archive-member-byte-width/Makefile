# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

$(info one=[$(wildcard lib.a(?))])
$(info two=[$(wildcard lib.a(??))])
.PHONY: all
all: lib.a(?)
	@printf 'prerequisites=[%s]\n' '$^'
