VPATH := inputs
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,local):
next: $$(KEY) ; @cat $< > selected
last: scan ; @cat selected $<
