-include generated.mk
$(info read=[$(MAKE_RESTARTS)] loaded=[$(LOADED)])
ifeq ($(MAKE_RESTARTS),)
FORCE := +
generated.mk:
	@$(FORCE)$(eval MAKEFLAGS += -t)printf "LOADED := ready\n" > $@
endif
later:
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info files=[$(wildcard build.out generated.mk launched extra expanded later)] restarts=[$(MAKE_RESTARTS)] loaded=[$(LOADED)]):
