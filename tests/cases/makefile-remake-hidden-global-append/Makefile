private TOKEN := hidden-old
VISIBLE := visible-old
DEST := TOKEN
PHASE := ordinary
define PATCH
$(DEST) += $(file >>append-effects.txt,token target=[$@] observed=[$(TOKEN)]/$(origin TOKEN))tail
VISIBLE += $(file >>append-effects.txt,visible target=[$@] observed=[$(VISIBLE)]/$(origin VISIBLE))more
endef
ACTION = $(info pre target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))$(let DEST,TOKEN,$(eval include append.mk))$(info post target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))
.PHONY: all later
include setup
$(info read restart=[$(MAKE_RESTARTS)] stage=[$(STAGE)])
all: setup .WAIT later
setup:
	@$(ACTION)$(info setup target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'setup value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > setup.txt; printf 'STAGE := ready\n' > setup
later:
	@$(info later target=[$@] token=[$(TOKEN)]/$(origin TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))printf 'later value=[%s] exported=[%s]\n' '$(TOKEN)' "$$WITNESS" > later.txt
