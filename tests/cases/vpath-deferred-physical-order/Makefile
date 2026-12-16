vpath %can inputs
.SECONDEXPANSION:
inputs/%: trigger ; @echo rebuilt=$@
.PHONY: trigger
DEFER := | inputs/scan
first: scan ; @true
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
