FORCE := +
build.out:
	@$(FORCE)$(eval MAKEFLAGS += -t)printf selected > launched
	@$(FORCE)printf sibling > extra
later:
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info files=[$(wildcard build.out generated.mk launched extra expanded later)] restarts=[$(MAKE_RESTARTS)] loaded=[$(LOADED)]):
