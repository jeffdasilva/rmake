private TOKEN := hidden-old
VISIBLE := visible-old
DEST := TOKEN
PHASE := ordinary
define PATCH
TOKEN += $(file >>append-effects.txt,token target=[$@] observed=[$(TOKEN)]/$(origin TOKEN))tail
VISIBLE += $(file >>append-effects.txt,visible target=[$@] observed=[$(VISIBLE)]/$(origin VISIBLE))more
endef
ACTION = $(info pre target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))$(let FRAME,lexical,$(eval $(value PATCH)))$(info post target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))
export WITNESS = $(if $(and $(filter setup,$@),$(filter function,$(PHASE))),$(ACTION))visible-$(VISIBLE)
.PHONY: all setup later
all: setup .WAIT later
setup:
	@$(eval PHASE := function)$(info shell witness=[$(shell printf '%s' "$$WITNESS")])$(eval PHASE := ordinary)$(info setup target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'setup value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > setup.txt
later:
	@$(info later target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'later value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > later.txt
