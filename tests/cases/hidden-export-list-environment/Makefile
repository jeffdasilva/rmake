private X := hidden
caller: export TRIGGER = $(eval unexport X)ready
caller: ; @printf 'trigger=[%s]\n' "$$TRIGGER"
%.next: export SNAP :::= $(X)
future.next:
	@printf 'snapshot=[%s]\n' "$$SNAP" >result
	@cat result
