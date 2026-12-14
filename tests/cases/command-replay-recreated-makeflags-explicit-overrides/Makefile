PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin SHADOW)
override undefine MARK
override undefine MAKEFLAGS
MAKEFLAGS = --silent -- $(MAKEOVERRIDES) SHADOW=direct
$(info read restart=[$(MAKE_RESTARTS)] flags=[$(value MAKEFLAGS)]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) shadow=[$(SHADOW)]/$(origin SHADOW))
PHASE := run
.PHONY: all
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] flags=[$(value MAKEFLAGS)]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) shadow=[$(SHADOW)]/$(origin SHADOW) side=[$(SIDE)]/$(origin SIDE)):
