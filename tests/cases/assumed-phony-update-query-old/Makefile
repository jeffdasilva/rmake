seed := $(shell touch -d @1600000000 main.c config.h; touch -d @1600000010 main.o)
.PHONY: config.h
.SECONDARY: config.h later
main.o: config.h head later
	@echo object
config.h: main.c
	@echo header
later:
	+@echo recursive; printf reached > marker
head:
	@echo head
