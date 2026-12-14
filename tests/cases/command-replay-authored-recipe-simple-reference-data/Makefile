MAKEOVERRIDES :=
define install
MAKEOVERRIDES = $(info expanded public alias)SIDE=public
override undefine MARK
endef
define flags
override MAKEFLAGS := --no-print-directory -- MARK=price$$(MAKEOVERRIDES)
endef
.PHONY: all after
all:
	@$(eval $(value install))$(let LOCAL,inside,$(eval $(value flags))$(info lexical=[$(LOCAL)] raw=[$(value MARK)]/$(origin MARK)))$(info caller raw=[$(value MARK)]/$(origin MARK)):
after:
	@$(info sibling raw=[$(value MARK)]/$(origin MARK))$(info sibling value=[$(MARK)]):
