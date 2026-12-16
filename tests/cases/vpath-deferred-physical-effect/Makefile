vpath %can inputs
.SECONDEXPANSION:
inputs/%: $$(file >trace,visited) ; @:
DEFER := inputs/scan
first: scan ; @$(file >scan,new):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
