PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
SWITCH = $(info switch phase=[$(PHASE)])--silent
.SECONDEXPANSION:
all: output.gen
%.gen: $$(let LOCAL,inside,$$(eval override MAKEFLAGS = $$$$(SWITCH) -- $$$$(MAKEOVERRIDES))$$(info inside=[$$(LOCAL)] mark=[$$(MARK)]/$$(origin MARK) side=[$$(SIDE)]/$$(origin SIDE))) $$(error after failure mark=[$$(MARK)]/$$(origin MARK) side=[$$(SIDE)]/$$(origin SIDE))
	@$(info recipe phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
$(info related phase=[$(PHASE)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
PHASE := run
