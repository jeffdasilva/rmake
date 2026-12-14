$(info read restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))
MAKEOVERRIDES :=
SWITCH = $(info prefix mark=[$(MARK)]/$(origin MARK))--silent
define install
MAKEOVERRIDES = $(info alias mark=[$(MARK)]/$(origin MARK))MARK=from-public SIDE=$(origin MARK)
override undefine MARK
endef
include generated.mk
.PHONY: all
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE) generated=[$(GEN)]):
generated.mk:
	@$(eval $(value install))$(let LOCAL,inside,$(eval override MAKEFLAGS = $$(SWITCH) -- $$(MAKEOVERRIDES))$(info lexical=[$(LOCAL)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE)))$(info caller mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE))$(MAKE) -f child.mk
	@printf 'GEN := generated\n' > generated.mk
