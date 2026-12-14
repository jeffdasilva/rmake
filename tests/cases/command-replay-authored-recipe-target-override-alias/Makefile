MAKEOVERRIDES :=
SWITCH = $(info prefix mark=[$(MARK)]/$(origin MARK))--silent
define install
MAKEOVERRIDES = $(info alias mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
endef
.PHONY: all after
all: MAKEOVERRIDES = $(info target override alias)SHADOW=from-target MARK=local
all: MAKEFLAGS = --silent -- $(MAKEOVERRIDES)
all:
	@$(eval $(value install))$(let LOCAL,inside,$(eval override MAKEFLAGS = $$(SWITCH) -- $$(MAKEOVERRIDES))$(info lexical=[$(LOCAL)] shadow=[$(value SHADOW)]/$(origin SHADOW) mark=[$(MARK)]/$(origin MARK)))$(info caller mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
after:
	@$(info sibling shadow=[$(value SHADOW)]/$(origin SHADOW) mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)):
