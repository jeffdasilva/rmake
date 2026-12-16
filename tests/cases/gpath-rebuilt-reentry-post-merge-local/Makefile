VPATH := inputs
spare: inputs/scan
.SECONDEXPANSION:
scan: ; @$(file >inputs/scan,created):
DEFER := inputs/scan scan
first: scan ; @$(file >scan,new):
next: $$(DEFER) ; @echo next=[$<][$^][$+][$|]
later: scan ; @echo later=[$<][$^]
