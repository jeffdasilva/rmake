VPATH := inputs
.SECONDEXPANSION:
DEFER := scan
first: FLAG = FIRST
next: FLAG = NEXT
.PHONY: force
%can: force ; @echo rebuild=$@:$(FLAG)
first: scan ; @:
writer: ; @$(file >scan,new):
next: writer $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
