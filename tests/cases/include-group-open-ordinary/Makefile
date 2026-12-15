include driver.mk config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MODE),blue)
$(shell touch -d @1500000000 input; touch -d @1550000000 config.mk driver.mk peer.mk)
hint.mk peer.mk &: input
	@$(info refresh=[$@] newer=[$?])printf "HINT := refreshed\n" > hint.mk; touch -d @1650000000 hint.mk
endif
touchpoint:
	@$(eval -include hint.mk)$(file >hint.mk,HINT := seed)$(shell touch -d @1520000000 hint.mk):
result: touchpoint .WAIT hint.mk
	@$(info result=[$(MAKE_RESTARTS)] mode=[$(MODE)] hint=[$(HINT)] list=[$(MAKEFILE_LIST)])echo $(MODE) > result
