private X := hidden
caller: export TRIGGER = $(eval export X)ready
caller: ; @$(info trigger=[$(shell printf %s "$$TRIGGER")]):
%.next: export SNAP :::= $(X)
future.next:
	@printf 'snapshot=[%s]\n' "$$SNAP" >result
	@cat result
