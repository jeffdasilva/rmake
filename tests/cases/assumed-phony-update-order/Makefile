seed := $(shell touch -d @1600000000 main.c config.h; touch -d @1600000010 main.o)
.PHONY: config.h FORCE
.SECONDARY: config.h
main.o: main.c | config.h
	@echo 'object=[$?]'; $(if $?,printf built > '$@',echo cached)
config.h: FORCE
	@echo 'header=[$?]'; printf generated > '$@'
