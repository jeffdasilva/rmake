middle: X := saved
override undefine X
X := root
owner: X := initial
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)])
middle: caller ; @$(VIEW):
owner sibling &: early middle late ; @$(VIEW):
early late: ; @$(VIEW):
caller: ; @$(VIEW)$(eval owner: X ?= $$(file >>unexpected,fallback)wrong)$(eval owner: CHECK := $$(info reread=[$$(X)|$$(origin X)|$$(flavor X)])):
