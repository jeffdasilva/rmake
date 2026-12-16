VPATH := inputs
.SECONDEXPANSION:
DEFER := scan
first: FLAG = FIRST
next: FLAG = NEXT
sca%: opt ; @echo selected=$@:$*:$<:$(FLAG)
.PHONY: force
%can: force ; @echo rebuild=$@:$(FLAG)
first: scan ; @touch -d @1500000000 scan; touch -d @1500000010 opt
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
