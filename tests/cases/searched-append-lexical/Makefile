VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
private X := hidden
EFFECT = $(file >>trace,suffix=[$@])tail
caller:: ;
caller:: ; @$(let X,local,$(eval include edit.mk))$(file >>trace,caller=[$@]):
%.next: export SNAP :::= $(X)
future.next:
	@printf 'SAVED := %s\n' "$$SNAP" >capture
result.mk: scan caller future.next
	@printf 'source=[%s]\n' '$<' >>trace
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=[%s] origin=[%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)' '$(origin X)'
	@cat trace
