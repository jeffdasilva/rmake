include driver.mk config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MODE),blue)
$(shell touch -d @1500000000 input; touch -d @1550000000 config.mk driver.mk)
.PHONY: force
driver.mk: export CACHE = $(eval -include hint.mk)$(file >hint.mk,HINT := seed)$(eval -include hint.mk)ok
driver.mk: force
	@touch -d @1520000000 hint.mk; echo ready > actions
hint.mk: input
	@$(info refresh=[$@] newer=[$?])printf "HINT := refreshed\n" > hint.mk; touch -d @1650000000 hint.mk
config.mk: driver.mk .WAIT hint.mk
	@$(info update=[$@] newer=[$?])printf "MODE := green\n" > config.mk
endif
result:
	@$(info result=[$(MAKE_RESTARTS)] mode=[$(MODE)] hint=[$(HINT)] list=[$(MAKEFILE_LIST)])echo $(MODE) > result
