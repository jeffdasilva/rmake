VPATH := inputs
inputs/scan:
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,local):
next: $$(KEY) ; @cat $< > new.copy
later: scan ; @cat $< > old.copy
show: ; @cat new.copy old.copy
