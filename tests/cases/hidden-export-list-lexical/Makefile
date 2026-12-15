private X := hidden
.SECONDEXPANSION:
EDIT = $(let X,local,$(eval export X))
caller: $$(EDIT)
	@:
%.next: export SNAP :::= $(X)
future.next:
	@printf 'snapshot=[%s]\n' "$$SNAP" >result
	@cat result
