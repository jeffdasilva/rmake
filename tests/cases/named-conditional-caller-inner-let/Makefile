saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
owner: X := before
EDIT = $(let X,inner,$(eval owner: X ?= $$(file >>unexpected,fallback)wrong))
owner: ; @$(eval saved: STEP := $$(EDIT))$(VIEW):
