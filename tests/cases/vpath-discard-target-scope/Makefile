VPATH := inputs
.SECONDEXPANSION:
DEFER := scan
first: FLAG = FIRST
next: FLAG = NEXT
scan: FLAG = original
.PHONY: force
%can: force ; @echo rebuild=$@:$(FLAG)
first: scan ; @$(file >scan,new):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
