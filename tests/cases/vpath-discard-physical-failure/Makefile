VPATH := inputs
.SECONDEXPANSION:
DEFER := inputs/scan
.PHONY: force
%can: force ; @false
first: scan ; @echo first
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
