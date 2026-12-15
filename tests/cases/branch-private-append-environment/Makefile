private X := hidden
EFFECT = $(file >>seen,suffix at [$@])tail
caller:: ;
caller: export TRIGGER = $(eval X += $$(EFFECT))ready
caller:: ; @printf 'trigger=[%s]\n' "$$TRIGGER" >>seen
%.next: export SNAP :::= $(X)
future.next:
	@printf 'snapshot=[%s]\n' "$$SNAP"
	@cat seen
