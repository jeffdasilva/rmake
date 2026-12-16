vpath %can inputs
GPATH := inputs
.SECONDEXPANSION:
inputs/%: trigger ; @echo built=$@
.PHONY: trigger
DEFER := inputs/scan scan
first: scan ; @$(file >scan,local):
writer: ; @$(file >scan,local):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
