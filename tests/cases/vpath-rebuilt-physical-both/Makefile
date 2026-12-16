VPATH := inputs
.SECONDEXPANSION:
%can: trigger ; @echo rebuilding=$@
.PHONY: trigger hidden
DEFER := inputs/scan scan
first: scan ; @:
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
