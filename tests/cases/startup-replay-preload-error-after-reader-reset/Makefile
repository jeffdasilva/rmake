# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
.DEFAULT_GOAL := all
$(info startup|$(or $(MAKE_RESTARTS),0)|$(HOME)|$(filter %/inc,$(.INCLUDE_DIRS)))

override HOME = reader
MAKEFLAGS += -I- -I~/inc
include settings.mk
$(info reader|$(or $(MAKE_RESTARTS),0)|$(SETTING)|$(MAKEFILE_LIST))
include generated.mk

generated.mk:
	@printf 'GEN := ready\n' >$@

all:
	@printf '%s\n' 'unexpected goal'
