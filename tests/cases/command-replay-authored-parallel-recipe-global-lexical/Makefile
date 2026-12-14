MAKEOVERRIDES :=
SWITCH = $(info prefix mark=[$(MARK)]/$(origin MARK))--silent
define install
MAKEOVERRIDES = $(info alias mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
endef
.PHONY: all after
all:
	@$(eval $(value install))$(let LOCAL,inside,$(eval override MAKEFLAGS = $$(SWITCH) -- $$(MAKEOVERRIDES))$(info lexical=[$(LOCAL)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)))$(info caller mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
after:
	@$(info sibling mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
