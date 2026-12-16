vpath %can inputs
spare: inputs/scan
.SECONDEXPANSION:
KEY := scan
first: scan ; @:
produce: ; @$(file >scan,local):
next: produce $$(KEY) ; @echo chosen=[$^]
last: scan ; @echo retained=[$<]
