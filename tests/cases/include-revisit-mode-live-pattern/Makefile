ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1600000000 config.mk peer.mk driver.mk)
endif
$(info read=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])
-include config.mk peer.mk
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
config.% peer.% &: force
	@$(eval MAKEFLAGS += -q)$(info source=[$@])echo $@ > marker
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])echo result > result.log
