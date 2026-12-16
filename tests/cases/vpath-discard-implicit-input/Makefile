VPATH := inputs
.SECONDEXPANSION:
DEFER := scan
first: FLAG = FIRST
next: FLAG = NEXT
.PHONY: FIRST NEXT
%can: $$(FLAG) ; @echo rebuild=$@:$<:$(FLAG)
first: scan ; @$(file >scan,new):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
