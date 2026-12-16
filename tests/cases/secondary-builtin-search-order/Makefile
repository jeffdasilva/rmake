VPATH := inputs
GPATH := inputs
spare: inputs/scan
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,local):
next: scan | $$(KEY) ; @echo normal=[$^] order=[$|]
last: scan ; @echo retained=[$<]
