build.out: export RUN_MODE = $(let label,ready,$(eval MAKEFLAGS += -Iprofiles -t)$(eval -include active.mk))enabled
build.out:
	@printf "%s\n" "$$RUN_MODE" > launched
later:
	@$(eval -include active.mk)$(file >expanded,called $(TAG))printf final > $@
verify:
	@+$(info ran=[$(file <launched)] targets=[$(wildcard build.out generated.mk later)] effects=[$(wildcard child expanded second)] value=[$(file <later)] restarts=[$(MAKE_RESTARTS)]):
