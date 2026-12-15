$(shell touch -d @1500000000 seed; touch -d @1550000000 later)
build.out: export RUN_MODE = $(eval MAKEFLAGS += -B)enabled
build.out:
	@printf "%s\n" "$$RUN_MODE" > launched
later: seed
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info ran=[$(file <launched)] targets=[$(wildcard build.out generated.mk later)] effects=[$(wildcard child expanded second)] value=[$(file <later)] restarts=[$(MAKE_RESTARTS)]):
