PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
SWITCH = $(info switch phase=[$(PHASE)])--silent
.SECONDEXPANSION:
all: MAKEFLAGS = --silent -- SHADOW=target
all: $$(let LOCAL,inside,$$(eval override MAKEFLAGS = $$$$(SWITCH) -- $$$$(MAKEOVERRIDES))$$(info shadow=[$$(SHADOW)]/$$(origin SHADOW) inside=[$$(LOCAL)] mark=[$$(MARK)]/$$(origin MARK) side=[$$(SIDE)]/$$(origin SIDE)))
$(info related phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
PHASE := run
all:
	@$(info recipe phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
