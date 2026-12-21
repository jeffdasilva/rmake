# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
.DEFAULT_GOAL := all
MAKE := ../bin/make
PHASE := $(or $(MAKE_RESTARTS),0)
ifneq ($(MAKE_RESTARTS),)
.POSIX:
endif
$(info read|$(PHASE)|$(MARK)|$(origin MARK)|$(SCOPE)|$(origin SCOPE))
MAKEOVERRIDES = MARK=public SCOPE=$(origin MARK)
all: MAKEFLAGS ?= $(error conditional RHS expanded)
generated.mk: MAKEFLAGS ?= $(error conditional RHS expanded)
$(info authored|$(PHASE)|$(MARK)|$(origin MARK)|$(SCOPE)|$(origin SCOPE))
include generated.mk

generated.mk:
	@$(info remake|$(PHASE)|$(MARK)|$(origin MARK)|$(SCOPE)|$(origin SCOPE))$(MAKE) -f child.mk LABEL=remake
	@printf 'GEN := ready\n' >$@

all:
	@$(info goal|$(PHASE)|$(MARK)|$(origin MARK)|$(SCOPE)|$(origin SCOPE)|$(GEN))$(MAKE) -f child.mk LABEL=goal
