VPATH := inputs
GPATH := inputs
.SECONDEXPANSION:
scan: trigger ; @echo built >$@
.PHONY: trigger
DEFER := scan scan
first: scan ; @echo local >scan
writer: ; @echo local >scan
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
