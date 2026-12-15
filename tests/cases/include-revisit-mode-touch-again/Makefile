ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1600000000 config.mk peer.mk driver.mk)
endif
$(info read=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])
include config.mk ./config.mk
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
.SECONDEXPANSION:
config.mk: $$(eval MAKEFLAGS += -qt) force
	@echo update > marker
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])echo result > result.log
