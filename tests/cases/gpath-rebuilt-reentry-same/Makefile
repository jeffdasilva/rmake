VPATH := inputs
GPATH := inputs
.SECONDEXPANSION:
inputs/%: trigger ; @echo built=$@
.PHONY: trigger
DEFER := scan inputs/scan
first: scan ; @:
writer: ; @:
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
