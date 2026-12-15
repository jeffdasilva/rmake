VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
scan: override X := local
.PHONY: force
force: ; @:
scan: force
	@$(eval include edit.mk)$(file >>trace,caller=[$@]):
future.next:
	@printf 'SAVED := %s\n' '$(X)' >capture
result.mk: scan future.next
	@printf 'source=[%s]\n' '$<' >>trace
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=[%s] origin=[%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)' '$(origin X)'
	@cat trace
