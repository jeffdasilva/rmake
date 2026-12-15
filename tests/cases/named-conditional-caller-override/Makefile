saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
owner: override X := fixed
EDIT = $(eval owner: X ?= $$(file >>unexpected,fallback)wrong)
owner: change ; @$(VIEW):
change: ; @$(eval saved: STEP := $$(EDIT)):
