ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1600000000 config.mk peer.mk driver.mk)
endif
$(info read=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])
-include driver.mk config.mk
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
driver.mk: config.mk
	@echo driver > driver.log
config.mk:: force
	@$(eval MAKEFLAGS += -n)$(info source=[$@])echo update > marker
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])echo result > result.log
