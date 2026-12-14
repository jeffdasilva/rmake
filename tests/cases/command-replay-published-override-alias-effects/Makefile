PHASE := read
override MAKEOVERRIDES = $(if $(filter run,$(PHASE)),$(eval ALIAS_COUNT += x))$(info alias phase=[$(PHASE)] steps=[$(words $(ALIAS_COUNT))])MARK=alias-$(words $(ALIAS_COUNT)) SIDE=$(origin MARK)
override undefine MARK
MAKEFLAGS += -s
$(info reader restart=[$(MAKE_RESTARTS)] phase=[$(PHASE)] flag=[$(value MAKEFLAGS)]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
PHASE := run
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] flag=[$(filter-out --jobserver-auth=%,$(value MAKEFLAGS))]/$(origin MAKEFLAGS)/$(flavor MAKEFLAGS) mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
