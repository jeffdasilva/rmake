caller: X := saved
override undefine X
X := root
owner: X += suffix
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)])
owner:: early caller late ; @$(VIEW):
early late: ; @$(VIEW):
caller: ; @$(VIEW)$(eval owner: X ?= $$(file >>unexpected,fallback)wrong)$(eval owner: CHECK := $$(info reread=[$$(X)|$$(origin X)|$$(flavor X)])):
owner:: ; @$(VIEW):
