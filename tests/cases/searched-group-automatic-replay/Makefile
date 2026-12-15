VPATH := inputs
inputs/scan:
include result.mk
ifeq ($(MAKE_RESTARTS),)
result.mk:
	@printf 'MODE := ready\n' >$@
else
.SECONDEXPANSION:
CHANGE = $(eval include edit.mk)
caller: $$(CHANGE)
	@:
owner peer &: seed seed | order
	@$(file >>trace,built=[$@|$<|$+|$|]):
inspect:
	@$(eval owner: READ := $$(file >capture,SAVED := [$$@|$$(origin @)|$$(flavor @)])):
endif
all: scan owner caller inspect
	@printf 'restart=[%s] mode=[%s]\n' '$(MAKE_RESTARTS)' '$(MODE)'
	@cat capture trace
