build.out: export RUN_MODE = $(eval MAKEFLAGS += -t)enabled
FORCE := +
build.out:
	@$(FORCE)printf selected > launched
later:
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info files=[$(wildcard build.out generated.mk launched extra expanded later)] restarts=[$(MAKE_RESTARTS)] loaded=[$(LOADED)]):
