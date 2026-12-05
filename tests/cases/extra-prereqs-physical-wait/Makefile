Makefile: ;
$(shell touch -m -d @1499999999 visible && touch -m -d @1500000000 all && touch -m -d @1600000000 .WAIT)
all: .EXTRA_PREREQS := ./.WAIT
all: visible ; @$(info $<:$^:$+:$?:$|):
