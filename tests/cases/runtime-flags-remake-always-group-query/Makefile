$(shell touch -d @1500000000 input; touch -d @1600000000 current.mk adjust.mk result)
$(info read=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])
-include adjust.mk ./adjust.mk current.mk
.PHONY: force
adjust.mk peer.mk &: force
	@$(eval MAKEFLAGS += --always-make)$(info group=[$@] flags=[$(firstword $(MAKEFLAGS))])echo adjust > adjust.log
current.mk: input
	@$(info refresh=[$@] newer=[$?])echo refresh > current.log
result: input
	@$(info goal=[$@] newer=[$?] flags=[$(firstword $(MAKEFLAGS))])echo result > result.log
