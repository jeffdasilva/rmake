private X := hidden
EFFECT = $(file >>seen,suffix at [$@])tail
caller:: ;
caller:: ; @$(eval X += $$(EFFECT))$(file >>seen,caller):
%.next: export SNAP :::= $(X)
future.next:
	@printf 'snapshot=[%s]\n' "$$SNAP"
	@cat seen
