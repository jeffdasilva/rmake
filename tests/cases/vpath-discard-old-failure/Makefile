VPATH := inputs
.SECONDEXPANSION:
DEFER := scan
.PHONY: force
%can: force ; @if test -f scan; then echo fresh; else echo broken >scan; false; fi
first: scan ; @echo first
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
