caller: X := saved
override undefine X
X := root
owner: X := initial
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)])
sibling owner &: early caller late ; @$(VIEW):
early late: ; @$(VIEW):
caller: ; @$(VIEW)$(eval owner: private X ?= $$(file >>unexpected,fallback)wrong)$(eval owner: CHECK := $$(info reread=[$$(X)|$$(origin X)|$$(flavor X)])):
