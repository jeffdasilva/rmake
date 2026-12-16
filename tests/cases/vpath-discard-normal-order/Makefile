VPATH := inputs
.SECONDEXPANSION:
DEFER := scan | inputs/scan
first: FLAG = FIRST
next: FLAG = NEXT
.PHONY: force
%can: force ; @echo rebuild=$@:$(FLAG)
first: scan ; @$(file >scan,new):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
