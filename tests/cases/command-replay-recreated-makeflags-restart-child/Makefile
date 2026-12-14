PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin SHADOW)
override undefine MARK
override undefine MAKEFLAGS
MAKEFLAGS = --silent -- SHADOW=ordinary
override MAKEFLAGS ?= $(error conditional RHS expanded)
include rebuilt.mk
rebuilt.mk:
	@printf 'STAMP := generated\n' > rebuilt.mk
$(info read restart=[$(MAKE_RESTARTS)] flags=[$(value MAKEFLAGS)]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) shadow=[$(SHADOW)]/$(origin SHADOW))
PHASE := run
.PHONY: all
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] flags=[$(value MAKEFLAGS)]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) shadow=[$(SHADOW)]/$(origin SHADOW) side=[$(SIDE)]/$(origin SIDE)):
	@$(MAKE) --no-print-directory -f child.mk
