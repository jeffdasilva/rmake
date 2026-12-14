PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
SWITCH = $(info switch phase=[$(PHASE)])--silent
.SECONDEXPANSION:
all: output.gen
%.gen: $$(let LOCAL,inside,$$(info selected origin=[$$(origin MAKEFLAGS)] flavor=[$$(flavor MAKEFLAGS)] public=[$$(findstring MAKEOVERRIDES,$$(value MAKEFLAGS))] hidden=[$$(findstring -*-command-variables-*-,$$(value MAKEFLAGS))])$$(eval override MAKEFLAGS ?= $$$$(error conditional RHS ran))$$(info canonical mark=[$$(MARK)]/$$(origin MARK) side=[$$(SIDE)]/$$(origin SIDE)))
	@$(info recipe phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
$(info related phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
PHASE := run
