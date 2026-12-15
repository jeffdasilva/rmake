saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
owner: X := before
EDIT = $(eval owner: X ?= $$(file >>unexpected,fallback)wrong)
owner: ; @$(let X,outer,$(eval saved: STEP := $$(EDIT)))$(VIEW):
