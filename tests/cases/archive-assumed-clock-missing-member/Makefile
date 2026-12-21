setup := $(shell touch -d @1600000000 one.o && ar rcsU lib.a one.o && rm one.o && touch -d @1600000020 lib.a)
lib.a(one.o): ;
client_time := $(shell touch -d @1600000030 client)
client: lib.a
	@printf 'link %s from %s\n' '$@' '$?'
input_time := $(shell touch -d @1600000040 source)
lib.a: source
	@printf 'archive from %s\n' '$?'
lib.a(absent.o): ;
