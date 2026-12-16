VPATH := inputs
GPATH := inputs
.SECONDEXPANSION:
inputs/scan: trigger ; @true
.PHONY: trigger
DEFER := inputs/scan | scan
first: scan ; @$(file >scan,local):
writer: ; @$(file >scan,local):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
