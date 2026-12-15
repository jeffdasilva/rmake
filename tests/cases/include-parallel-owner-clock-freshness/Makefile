ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1550000000 config.mk; touch -d @1600000000 input)
endif
include source.mk config.mk
$(info read=[$(MAKE_RESTARTS)] color=[$(COLOR)])
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
source.mk: force
	@$(shell printf 'COLOR := green\n' > config.mk; touch -d @1650000000 config.mk):
config.mk: input
	@$(info refresh=[$@] newer=[$?])touch -d @1580000000 config.mk
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] color=[$(COLOR)])echo $(COLOR) > result
