VPATH := inputs
.SECONDEXPANSION:
DEFER := scan
.PHONY: force
%can: force ; @test ! -f scan
first: scan ; @$(file >scan,new):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|][$?]
later: scan ; @echo later=[$<][$^]
