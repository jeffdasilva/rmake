MAKEFLAGS += --debug=v
VPATH = stage
GPATH = stage
setup := $(shell mkdir stage && touch -d @1600000000 one.o)
lib.a:
	@ar rcsU stage/lib.a one.o && touch -d @1600000020 stage/lib.a
lib.a(one.o): ;
lib.a(absent.o): ;
