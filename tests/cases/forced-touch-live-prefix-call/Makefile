marker = +
build.out:
	@$(call marker)$(let user,ready,$(eval MAKEFLAGS += -t))printf selected > launched
later: build.out
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info files=[$(wildcard build.out generated.mk launched extra expanded later)] restarts=[$(MAKE_RESTARTS)] loaded=[$(LOADED)]):
