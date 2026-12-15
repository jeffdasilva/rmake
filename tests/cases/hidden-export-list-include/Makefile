private X := hidden
caller: .SHELLFLAGS = $(eval include adjust.mk)-c
caller: ; @:
%.next: export SNAP :::= $(X)
future.next:
	@printf 'snapshot=[%s]\n' "$$SNAP" >result
	@cat result
