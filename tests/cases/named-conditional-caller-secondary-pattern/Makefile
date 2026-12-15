saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
%.out: X := matched
EDIT = $(eval item.out: X ?= $$(file >>unexpected,fallback)wrong)
DEFER = $(eval saved: STEP := $$(EDIT))
.SECONDEXPANSION:
%.out: $$(DEFER) child ; @$(VIEW):
child: ; @$(VIEW):
