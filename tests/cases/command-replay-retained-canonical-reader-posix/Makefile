.POSIX:
PHASE := read
$(info read restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
$(info retained public=[$(findstring MAKEOVERRIDES,$(value MAKEFLAGS))] hidden=[$(findstring -*-command-variables-*-,$(value MAKEFLAGS))] origin=[$(origin MAKEFLAGS)]/$(flavor MAKEFLAGS))
MAKEFLAGS ?= $(error conditional RHS ran)
$(info reader restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
PHASE := run
.PHONY: all
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE) rebuilt=[$(STAMP)]):
