caller: X := saved
override undefine X
X := root
owner: X := initial
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)])
owner sibling &: early caller late ; @$(VIEW):
early late: ; @$(VIEW):
caller: ; @$(VIEW)$(let X,mask,$(eval owner: X ?= $$(file >>unexpected,fallback)wrong))$(eval owner: CHECK := $$(info reread=[$$(X)|$$(origin X)|$$(flavor X)])):
