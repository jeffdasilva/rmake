VPATH := inputs
inputs/scan:
include result.mk
ifeq ($(MAKE_RESTARTS),)
caller: override X := local
caller:: ;
caller:: ; @$(eval include edit.mk)$(file >>trace,caller=[$@]):
future.next:
	@printf 'SAVED := %s\n' '$(X)' >capture
result.mk: scan caller future.next
	@printf 'source=[%s]\n' '$<' >>trace
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=[%s] origin=[%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)' '$(origin X)'
	@cat trace
