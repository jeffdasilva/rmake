VPATH := inputs
GPATH := inputs
.SECONDEXPANSION:
inputs/%: trigger ; @echo built=$@
.PHONY: trigger
DEFER := scan inputs/scan
first: scan ; @$(file >scan,local):
writer: ; @$(file >scan,local):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
