build.out: export RUN_MODE = $(let MAKEFLAGS,-s,$(eval MAKEFLAGS += -t))enabled
build.out:
	@printf "%s\n" "$$RUN_MODE" > launched
later:
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info ran=[$(file <launched)] targets=[$(wildcard build.out generated.mk later)] effects=[$(wildcard child expanded second)] value=[$(file <later)] restarts=[$(MAKE_RESTARTS)]):
