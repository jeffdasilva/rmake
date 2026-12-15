$(shell touch -d @1500000000 input; touch -d @1600000000 current.mk adjust.mk result)
$(info read=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])
include bootstrap.mk
ifeq ($(READY),yes)
include adjust.mk current.mk
.PHONY: force
adjust.mk: force
	@$(eval MAKEFLAGS += -s)$(info adjust=[$(firstword $(MAKEFLAGS))])echo adjust > adjust.log
else
bootstrap.mk:
	@printf 'READY := yes\n' > $@
endif
current.mk: input
	@$(info refresh=[$@] newer=[$?])echo refresh > current.log
result: input
	@$(info goal=[$@] newer=[$?] flags=[$(firstword $(MAKEFLAGS))])echo result > result.log
