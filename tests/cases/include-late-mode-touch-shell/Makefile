$(shell touch -d @1600000001 parent && touch -d @1600000000 inc.mk)
.PHONY: inc.mk all open
all: open .WAIT parent
open: SHELL = $(eval include inc.mk)/bin/sh
open:
	@+printf 'opened\n' > opened.txt
parent: inc.mk
	@printf 'parent [%s] [%s] [%s]\n' '$@' '$<' '$?' > updated.txt
inc.mk:
	@printf 'source [%s]\n' '$@' > ran.txt
