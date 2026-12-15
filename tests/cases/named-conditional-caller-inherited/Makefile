saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
outer: X := ancestor
EDIT = $(eval owner: X ?= $$(file >>unexpected,fallback)wrong)
CALL = $(eval saved: STEP := $$(EDIT))
outer: owner sibling ; @$(VIEW):
owner: change ; @$(VIEW):
change: ; @$(eval carrier: NEXT := $$(CALL)):
sibling after: ; @$(VIEW):
