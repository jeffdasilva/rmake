setup := $(shell mkdir stage && printf 'object\n' >one.o && touch -d @1600000000 one.o && touch -d @1600000010 client)
VPATH = stage
GPATH = stage
lib.a:: one.o
	@attempt=0; until test -f gatef; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; ar rcsD stage/lib.a one.o; touch published; n=0; until test -f finish; do n=$$((n+1)); test $$n -lt 200 || exit 9; sleep 0.01; done
lib.a:: one.o
	@printf '%s\n' '$@|$<|$^|$?' >receipt; false
lib.a(one.o): ;
client: lib.a
	@printf '%s\n' '$@|$^|$?' >linked
.PHONY: release
release:
	@$(file >ready)
task:
	@attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; echo task >task
gate: task
	@$(shell sh wait-head.sh)test "$(.SHELLSTATUS)" = 0
.PHONY: done
done: gate
	@$(file >finish):
