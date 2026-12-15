$(shell touch -d @1500000000 seed; touch -d @1550000000 later)
-include generated.mk
$(info read=[$(MAKE_RESTARTS)] loaded=[$(LOADED)])
ifeq ($(MAKE_RESTARTS),)
apply = $(eval include activate.mk)
generated.mk: export RUN_MODE = $(call apply,ready)enabled
generated.mk:
	@printf "%s\n" "$$RUN_MODE" > launched
endif
later: seed
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info ran=[$(file <launched)] targets=[$(wildcard build.out generated.mk later)] effects=[$(wildcard child expanded second)] value=[$(file <later)] restarts=[$(MAKE_RESTARTS)]):
