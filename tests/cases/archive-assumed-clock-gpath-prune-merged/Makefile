MAKEFLAGS += --debug=v
VPATH = stage
GPATH = stage
setup := $(shell mkdir stage && touch -d @1600000000 one.o && ar rcsU stage/lib.a one.o && rm one.o && touch -d @1600000020 stage/lib.a && touch -d @1600000030 client)
lib.a(one.o): ;
lib.a: ;
client: lib.a
	@printf 'link %s from %s\n' '$@' '$?'
other: stage/lib.a
