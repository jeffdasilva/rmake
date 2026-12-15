caller: X := saved
override undefine X
X := root
owner: export X := before
owner sibling &: ; @$(info built=[$(X)|$(origin X)]):
caller:
	@$(eval owner: X ?= $$(file >>unexpected,fallback)wrong)$(eval owner: CHECK := $$(info seen=[$$(X)|$$(origin X)|$$(flavor X)])):
