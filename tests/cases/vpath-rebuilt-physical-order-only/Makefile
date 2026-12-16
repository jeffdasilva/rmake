VPATH := inputs
.SECONDEXPANSION:
scan: trigger ; @echo rebuilding=$@
.PHONY: trigger hidden
DEFER := scan | inputs/scan
first: scan ; @:
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
