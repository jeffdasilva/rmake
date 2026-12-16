VPATH := inputs
GPATH := inputs
.SECONDEXPANSION:
inputs/%: trigger ; @echo rebuilt=$@
.PHONY: trigger
DEFER := inputs/scan
first: scan ; @:
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
