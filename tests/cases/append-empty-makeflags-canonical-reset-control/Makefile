.SECONDEXPANSION:
parent: $$(eval MAKEFLAGS += -k)$$(file >>reads,seed-complete) setup child.foo sibling.foo
	@$(info parent=[$(MAKEFLAGS)]):
setup: ; @$(eval MAKEFLAGS += -S)$(info setup=[$(MAKEFLAGS)]):
child.foo: ; @$(eval include edit.mk)$(file >>reads,append-complete)$(info child=[$(MAKEFLAGS)]):
sibling.foo: ; @$(info sibling=[$(MAKEFLAGS)]):
after: ; @$(info after=[$(MAKEFLAGS)]):
