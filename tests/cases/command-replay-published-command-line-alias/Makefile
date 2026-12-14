PHASE := read

override undefine MARK
MAKEFLAGS += -s
$(info reader restart=[$(MAKE_RESTARTS)] phase=[$(PHASE)] flag=[$(value MAKEFLAGS)]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
PHASE := run
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] flag=[$(filter-out --jobserver-auth=%,$(value MAKEFLAGS))]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
