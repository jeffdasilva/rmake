caller: X := saved
override undefine X
X := root
outer: X := inherited
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)])
outer sibling &: owner ; @$(VIEW):
owner: early caller late ; @$(VIEW):
early late: ; @$(VIEW):
caller: ; @$(VIEW)$(eval owner: X ?= $$(file >>unexpected,fallback)wrong)$(eval owner: CHECK := $$(info reread=[$$(X)|$$(origin X)|$$(flavor X)])):
