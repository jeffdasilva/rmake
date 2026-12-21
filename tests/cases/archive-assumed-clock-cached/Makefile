setup := $(shell touch -d @1600000000 one.o && ar rcsU lib.a one.o && rm one.o && touch -d @1600000020 lib.a)
lib.a(one.o): ;
clients := $(shell touch -d @1600000030 before after)
before after: lib.a
	@printf 'link %s from %s\n' '$@' '$?'
