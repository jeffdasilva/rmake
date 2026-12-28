VPATH = stage later
GPATH = stage later
setup := $(shell mkdir stage later && printf 'member\n' >one.o && touch -d @1600000000 one.o)
lib.a:: one.o
	@attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; ar rcsD stage/lib.a one.o && touch -d @1600000020 stage/lib.a
lib.a:: one.o
	@printf '%s\n' '$@|$<|$^|$?' >receipt; mv stage/lib.a later/lib.a
lib.a(one.o): ;
client: lib.a
	@printf '%s\n' '$@|$^|$?' >linked
.PHONY: release
release:
	@$(file >ready)
