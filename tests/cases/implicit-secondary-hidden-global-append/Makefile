.SECONDEXPANSION:
private TOKEN := hidden-old
VISIBLE := visible-old
DEST := TOKEN
PHASE := ordinary
define PATCH
$(DEST) += $(file >>append-effects.txt,token target=[$@] observed=[$(TOKEN)]/$(origin TOKEN))tail
VISIBLE += $(file >>append-effects.txt,visible target=[$@] observed=[$(VISIBLE)]/$(origin VISIBLE))more
endef
ACTION = $(info pre target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))$(let DEST,TOKEN,$(eval $(value PATCH)))$(info post target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))
.PHONY: all later
all: setup .WAIT later
se%: $$(ACTION)
	@$(info setup target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'setup value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > setup.txt
later:
	@$(info later target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'later value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > later.txt
