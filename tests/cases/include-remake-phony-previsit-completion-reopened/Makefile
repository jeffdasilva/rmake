ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent && touch -d @1600000003 fresh-input)
endif
$(info reader restart=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)])
-include gen.mk
ifeq ($(GEN),)
.PHONY: inc.mk
gen.mk: open .WAIT inc.mk miss release .WAIT parent
	@printf 'GEN := ready\n' > $@
inc.mk: fresh-input
	@printf '02 owner start\n' >> events.txt; printf 'owner start\n' > owner-started.txt; attempt=0; until test -f released.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf '06 owner completion\n' >> events.txt; printf 'owner completed\n' > owner-finished.txt
ready:
	@printf 'ready\n' > ready.txt
open: ready
	@$(let FRAME,lexical,$(eval include inc.mk))printf '01 opener child\n' >> events.txt; printf 'opened [%s]\n' '$(VALUE)' > opened.txt
miss: open live
	@$(shell rm inc.mk)$(let FRAME,lexical,$(eval -include inc.mk))printf 'VALUE := restored\n' > inc.mk; touch -d @1600000002 inc.mk; printf '04 later child\n' >> events.txt; printf 'missed\n' > missed.txt
release: miss
	@$(let FRAME,lexical,$(eval include inc.mk))printf '05 release child\n' >> events.txt; printf 'released\n' > released.txt
parent: inc.mk
	@printf '07 dependent child\n' >> events.txt; printf 'parent dep=[%s]\n' '$<' > parent-ran.txt
live:
	@attempt=0; until test -f owner-started.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf '03 live confirmation\n' >> events.txt; printf 'live\n' > owner-live.txt
endif
.PHONY: all
all:
	@printf 'goal rst=[%s] files=[%s]\n' '$(MAKE_RESTARTS)' '$(MAKEFILE_LIST)' > goal.txt
