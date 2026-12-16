vpath %can inputs
.SECONDEXPANSION:
inputs/%: $$(info searching=$$@) missing ; @:
DEFER := inputs/scan
first: scan ; @:
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
all: first next later ; @:
