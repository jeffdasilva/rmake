build.out: export RUN_MODE = $(eval MAKEFLAGS += -t)enabled
build.out:
	@printf "%s\n" "$$RUN_MODE" > launched
	@printf more > second
later:
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info ran=[$(file <launched)] targets=[$(wildcard build.out generated.mk later)] effects=[$(wildcard child expanded second)] value=[$(file <later)] restarts=[$(MAKE_RESTARTS)]):
