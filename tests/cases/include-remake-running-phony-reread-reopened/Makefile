ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent && touch -d @1600000002 pool/inc.mk)
endif
VPATH := pool
GPATH := pool
$(info reader restart=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)])
include gen.mk
ifeq ($(GEN),)
.PHONY: inc.mk
gen.mk: inc.mk open miss release .WAIT parent
	@printf 'GEN := ready\n' > $@
inc.mk:
	@printf 'owner start\n' > owner-started.txt; attempt=0; until test -f released.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf 'owner completed\n' > owner-finished.txt
ready:
	@attempt=0; until test -f owner-started.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf 'ready\n' > ready.txt
open: ready
	@$(let FRAME,lexical,$(eval include inc.mk))printf 'opened [%s]\n' '$(VALUE)' > opened.txt
miss: open
	@$(shell rm inc.mk)$(let FRAME,lexical,$(eval -include inc.mk))printf 'VALUE := recreated\n' > inc.mk; touch -d @1600000000 inc.mk; printf 'missed\n' > missed.txt
release: miss
	@$(let FRAME,lexical,$(eval include inc.mk))printf 'released\n' > released.txt
parent: inc.mk
	@printf 'parent dep=[%s]\n' '$<' > parent-ran.txt
endif
.PHONY: all
all:
	@printf 'goal rst=[%s] files=[%s]\n' '$(MAKE_RESTARTS)' '$(MAKEFILE_LIST)' > goal.txt
