ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1550000000 config.mk; touch -d @1600000000 input)
endif
-include source.mk config.mk
$(info read=[$(MAKE_RESTARTS)] color=[$(COLOR)])
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
source.mk: force
	@printf 'COLOR := green\n' > config.mk; touch -d @1650000000 config.mk
config.mk:
config.% peer.% &: input
	@$(info refresh=[$@] newer=[$?])echo refreshed > actions
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] color=[$(COLOR)])echo $(COLOR) > result
