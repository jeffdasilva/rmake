VPATH := inputs
GPATH := inputs
.SECONDEXPANSION:
scan: trigger ; @echo built=$@
.PHONY: trigger
DEFER := scan
first: scan ; @$(file >scan,local):
writer: ; @$(file >scan,local):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
