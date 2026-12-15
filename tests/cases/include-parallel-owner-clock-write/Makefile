ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1550000000 config.mk)
endif
include source.mk config.mk
$(info read=[$(MAKE_RESTARTS)] color=[$(COLOR)])
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
source.mk: force
	@$(file >config.mk,COLOR := green):
config.mk: force
	@$(info refresh=[$@] newer=[$?])echo refreshed > actions
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] color=[$(COLOR)])$(MAKE) --no-print-directory -f child.mk SHADE=$(COLOR) generate
