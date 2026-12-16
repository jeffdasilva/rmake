VPATH := inputs
.SECONDEXPANSION:
DEFER = $(file >scan,new)scan
first: FLAG = FIRST
next: FLAG = NEXT
.PHONY: force
%can: force ; @echo rebuild=$@:$(FLAG)
first: scan ; @:
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
