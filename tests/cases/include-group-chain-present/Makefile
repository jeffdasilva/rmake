include driver.mk config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1520000000 seed; touch -d @1550000000 config.mk driver.mk peer.mk; touch -d @1540000000 recent; touch -d @1650000000 fresh)
.PHONY: force
driver.mk: force
	@$(file >hint.mk,HINT := seed)$(shell touch -r seed hint.mk):
hint.mk peer.mk &:: recent
	@$(info head=[$@] newer=[$?])cp -p fresh hint.mk
hint.mk peer.mk &:: recent
	@$(info tail=[$@] newer=[$?])echo tail > tail.log
config.mk: peer.mk
	@$(info update=[$@] newer=[$?])printf "MODE := green\n" > config.mk
else
include hint.mk
endif
result:
	@$(info result=[$(MAKE_RESTARTS)] mode=[$(MODE)] hint=[$(HINT)] list=[$(MAKEFILE_LIST)])echo $(MODE) > result
