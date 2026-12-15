-include generated.mk
$(info read=[$(MAKE_RESTARTS)] loaded=[$(LOADED)])
ifeq ($(MAKE_RESTARTS),)
generated.mk:
	@$(eval MAKEFLAGS += -t)+printf selected > launched
endif
later:
	@$(file >expanded,called)printf final > $@
verify:
	@+$(info files=[$(wildcard build.out generated.mk launched extra expanded later)] restarts=[$(MAKE_RESTARTS)] loaded=[$(LOADED)]):
