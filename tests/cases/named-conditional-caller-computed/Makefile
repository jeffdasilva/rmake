saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
owner: KEY := X
owner: X := before
EDIT = $(eval owner: $$(KEY) ?= $$(file >>unexpected,fallback)wrong)
saved: ; @$(VIEW):
owner: change ; @$(VIEW):
change: ; @$(eval saved: STEP := $$(EDIT)):
