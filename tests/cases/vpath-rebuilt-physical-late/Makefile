VPATH := inputs
.SECONDEXPANSION:
scan: ; @$(file >inputs/scan,new):
.PHONY: trigger hidden
DEFER := inputs/scan scan
first: scan ; @:
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
