PHASE := read
override MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
MAKEFLAGS += -s
$(info reader restart=[$(MAKE_RESTARTS)] phase=[$(PHASE)] flag=[$(value MAKEFLAGS)]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
include rebuilt.mk
rebuilt.mk:
	@printf 'STAMP := generated\n' > rebuilt.mk
PHASE := run
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] flag=[$(filter-out --jobserver-auth=%,$(value MAKEFLAGS))]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
	@$(MAKE) --no-print-directory -f child.mk
