setup := $(shell mkdir stage && printf 'member\n' >one.o && touch -d @1600000000 one.o)
lib.a:: one.o
lib.a:: one.o
	@attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; ar rcsD lib.a one.o
lib.a(one.o): ;
.PHONY: release
release:
	@$(file >ready)
