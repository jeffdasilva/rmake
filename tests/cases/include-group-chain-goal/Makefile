include driver.mk config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1500000000 input; touch -d @1520000000 seed; touch -d @1550000000 config.mk driver.mk peer.mk)
discover:
	@$(eval -include hint.mk)$(file >hint.mk,HINT := seed)$(shell touch -r seed hint.mk):
hint.mk peer.mk &:: input
	@$(info head=[$@] newer=[$?])echo head > head.log
hint.mk:: input
	@$(info tail=[$@] newer=[$?])echo tail > tail.log
else
include hint.mk
endif
result: discover .WAIT hint.mk
	@$(info result=[$(MAKE_RESTARTS)] mode=[$(MODE)] hint=[$(HINT)] list=[$(MAKEFILE_LIST)])echo $(MODE) > result
