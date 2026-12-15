VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
owner peer &: seed seed | order
	@$(file >>trace,built=[$@|$<|$+|$|]):
caller: ; @$(eval include edit.mk):
inspect:
	@$(eval owner: READ := $$(file >capture,SAVED := [$$@|$$(origin @)|$$(flavor @)])):
result.mk: scan owner caller inspect
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=%s\n' '$(MAKE_RESTARTS)' '$(SAVED)'
	@cat trace
