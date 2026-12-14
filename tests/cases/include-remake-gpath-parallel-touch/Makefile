VPATH := pool
GPATH := pool
$(info read rst=[$(MAKE_RESTARTS)] flags=[$(firstword $(MAKEFLAGS))])
include gen.mk
ifeq ($(GEN),)
gen.mk: held release
	@printf 'GEN := ready\n' > $@; printf 'remake rst=[%s] flags=[%s]\n' '$(MAKE_RESTARTS)' '$(firstword $(MAKEFLAGS))' > remake.txt
.PHONY: held release
held:
	@printf 'held start\n' > held-started.txt; attempt=0; until test -f released.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf 'held completed\n' > held-completed.txt
release:
	@attempt=0; until test -f held-started.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf 'released\n' > released.txt
endif
.PHONY: all another
all:
	@printf 'goal rst=[%s] flags=[%s]\n' '$(MAKE_RESTARTS)' '$(firstword $(MAKEFLAGS))' > goal.txt
another:
	@printf 'another rst=[%s]\n' '$(MAKE_RESTARTS)' > another.txt
