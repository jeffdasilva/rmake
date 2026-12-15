private X := hidden
caller: .SHELLFLAGS = $(eval export X)-c
caller: ; @:
%.next: export SNAP :::= $(X)
future.next:
	@printf 'snapshot=[%s]\n' "$$SNAP" >result
	@cat result
