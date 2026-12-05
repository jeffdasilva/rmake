# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

$(info literal-first=[$(wildcard lib.a([3[:digit:]]))])
$(info class-first=[$(wildcard lib.a([[:digit:]3]))])
$(info wildcard-only=[$(wildcard lib.a(?*))])
$(info explicit-dot=[$(wildcard lib.a(.?))])
.PHONY: all
all: lib.a([3[\:digit\:]])
	@printf 'prerequisites=[%s]\n' '$^'
