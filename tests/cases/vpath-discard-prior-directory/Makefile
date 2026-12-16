VPATH := prior inputs
.SECONDEXPANSION:
DEFER := scan
first: FLAG = FIRST
next: FLAG = NEXT
.PHONY: force
%can: force ; @echo rebuild=$@:$(FLAG)
first: scan ; @$(file >prior/scan,new):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
