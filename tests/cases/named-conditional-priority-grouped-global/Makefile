caller: X := saved
override undefine X
X := root
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)])
owner sibling &: early caller late ; @$(VIEW):
early late: ; @$(VIEW):
caller: ; @$(VIEW)$(eval owner: X ?= $$(file >>unexpected,fallback)wrong)$(eval owner: CHECK := $$(info reread=[$$(X)|$$(origin X)|$$(flavor X)])):
inspect: ; @$(VIEW):
