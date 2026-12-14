private TOKEN := hidden-old
VISIBLE := visible-old
DEST := TOKEN
PHASE := ordinary
define PATCH
TOKEN += $(file >>append-effects.txt,token target=[$@] observed=[$(TOKEN)]/$(origin TOKEN))tail
VISIBLE += $(file >>append-effects.txt,visible target=[$@] observed=[$(VISIBLE)]/$(origin VISIBLE))more
endef
ACTION = $(info pre target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))$(let FRAME,lexical,$(eval include append.mk))$(info post target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))
.PHONY: all setup later
all: later .WAIT setup
setup:
	@$(eval later: CAP := $$(ACTION)ready)$(info setup target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'setup value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > setup.txt
later:
	@$(info later target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'later value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > later.txt
