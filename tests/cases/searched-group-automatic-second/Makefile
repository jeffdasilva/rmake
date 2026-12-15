VPATH := inputs
inputs/scan:
include result.mk
ifeq ($(MAKE_RESTARTS),)
owner peer &: seed seed | order
	@$(file >>trace,built=[$@|$<|$+|$|]):
EDIT = $(eval include edit.mk)
caller: ; @$(eval bridge: CHECK := $$(EDIT)):
inspect:
	@$(eval peer: READ := $$(file >capture,SAVED := [$$^|$$(origin ^)|$$(flavor ^)])):
result.mk: scan peer caller inspect
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=%s\n' '$(MAKE_RESTARTS)' '$(SAVED)'
	@cat trace
