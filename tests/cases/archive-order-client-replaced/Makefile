setup := $(shell mkdir stage && printf 'member\n' >one.o && touch -d @1600000000 one.o && touch -d @1600000030 client)
lib.a:: one.o
	@attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; ar rcsD lib.a one.o && touch -d @1600000020 lib.a
lib.a:: one.o
	@touch -d @1600000040 lib.a; false
lib.a(one.o): ;
client: lib.a
	@printf '%s\n' '$@|$^|$?' >linked
.PHONY: release
release:
	@$(file >ready)
