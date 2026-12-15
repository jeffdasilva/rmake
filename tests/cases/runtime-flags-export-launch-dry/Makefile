-include generated.mk
$(info read=[$(MAKE_RESTARTS)] loaded=[$(LOADED)])
ifeq ($(MAKE_RESTARTS),)
generated.mk: export RUN_MODE = $(eval MAKEFLAGS += -n)enabled
generated.mk:
	@printf "%s\n" "LOADED := ready" > $@
endif
later:
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info ran=[$(file <launched)] targets=[$(wildcard build.out generated.mk later)] effects=[$(wildcard child expanded second)] value=[$(file <later)] restarts=[$(MAKE_RESTARTS)]):
