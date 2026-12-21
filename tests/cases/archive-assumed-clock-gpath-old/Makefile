VPATH = stage
GPATH = stage
setup := $(shell mkdir stage && touch -d @1600000000 one.o && ar rcsU stage/lib.a one.o && rm one.o && touch -d @1600000010 older && touch -d @1600000020 stage/lib.a && touch -d @1600000030 client && touch -d @1600000040 source)
lib.a(one.o): ;
lib.a(absent.o): ;
older client: lib.a
	@printf 'link %s from %s\n' '$@' '$?'
lib.a: source
	@printf 'refresh %s\n' '$@'
	@touch updated
