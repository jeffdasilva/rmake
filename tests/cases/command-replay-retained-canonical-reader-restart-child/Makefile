PHASE := read
$(info read restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
$(info retained public=[$(findstring MAKEOVERRIDES,$(value MAKEFLAGS))] hidden=[$(findstring -*-command-variables-*-,$(value MAKEFLAGS))] origin=[$(origin MAKEFLAGS)]/$(flavor MAKEFLAGS))
include conditional.mk
$(info reader restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
include rebuilt.mk
rebuilt.mk:
	@printf 'STAMP := generated\n' > rebuilt.mk
PHASE := run
.PHONY: all
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE) rebuilt=[$(STAMP)])$(MAKE) -f child.mk
