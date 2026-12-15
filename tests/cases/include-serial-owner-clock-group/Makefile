ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1550000000 config.mk)
endif
include source.mk config.mk
$(info read=[$(MAKE_RESTARTS)] color=[$(COLOR)])
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
source.mk: force
	@printf 'COLOR := green\n' > config.mk; touch -d @1650000000 config.mk
config.mk peer.mk &: force
	@$(info refresh=[$@] newer=[$?])echo refreshed > actions
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] color=[$(COLOR)])$(MAKE) --no-print-directory -f child.mk SHADE=$(COLOR) generate
