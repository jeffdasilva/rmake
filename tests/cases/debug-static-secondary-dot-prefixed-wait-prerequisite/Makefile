Makefile: ;
$(shell touch -m -d @1600000000 all && touch -m -d @1600000002 .WAIT)
.SECONDEXPANSION:
INPUT := ./.WAIT
all: a%: $$(INPUT) ; @$(file >seen,$<|$^|$+|$?|$||$*):
