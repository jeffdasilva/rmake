# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
.DEFAULT_GOAL := all
phase := $(or $(MAKE_RESTARTS),0)
$(file >>seen,startup|$(phase)|$(HOME)|$(filter %/inc,$(.INCLUDE_DIRS))|$(MAKEFILE_LIST))

override HOME = $(if $(MAKE_RESTARTS),reader-after,reader-before)
MAKEFLAGS += -I- -I~/inc
include settings.mk
$(file >>seen,reader|$(phase)|$(HOME)|$(filter %/inc,$(.INCLUDE_DIRS))|$(MAKEFILE_LIST))
include generated.mk

generated.mk:
	@printf 'GEN := ready\n' >$@

all:
	@cat seen
	@printf 'goal|%s|%s|%s|%s\n' '$(phase)' '$(PRELOAD)' '$(SETTING)' '$(GEN)'
