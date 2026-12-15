VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
result.mk:
	@printf 'MODE := ready\n' >$@
else
.SECONDEXPANSION:
caller: override X := local
CHANGE = $(eval include edit.mk)
caller: $$(CHANGE)
	@$(file >>trace,caller=[$@]):
future.next:
	@printf 'SAVED := %s\n' '$(X)' >capture
endif
all: scan caller future.next
	@printf 'restart=[%s] mode=[%s] source=[%s]\n' '$(MAKE_RESTARTS)' '$(MODE)' '$<'
	@cat capture trace
