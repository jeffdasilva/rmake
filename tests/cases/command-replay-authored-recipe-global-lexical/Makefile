MAKEOVERRIDES :=
SWITCH = $(info prefix mark=[$(MARK)] origin=[$(origin MARK)])--silent
define install
MAKEOVERRIDES = $(info alias mark=[$(MARK)] origin=[$(origin MARK)])MARK=from-public SIDE=$(origin MARK)
override undefine MARK
endef
.PHONY: all after
all: ; @$(eval $(value install))$(let LOCAL,inside,$(eval override MAKEFLAGS = $$(SWITCH) -- $$(MAKEOVERRIDES))$(info lexical=[$(LOCAL)] mark=[$(MARK)] origin=[$(origin MARK)]))$(info after-let=[$(MARK)]/$(origin MARK) side=[$(SIDE)])printf 'env=[%s]\n' "$$MAKEFLAGS"
after: ; @$(info sibling=[$(MARK)]/$(origin MARK) side=[$(SIDE)]):
