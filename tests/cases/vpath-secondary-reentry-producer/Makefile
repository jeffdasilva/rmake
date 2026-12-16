VPATH := inputs
spare: inputs/scan
.SECONDEXPANSION:
KEY := scan
first: scan ; @:
produce: ; @$(file >scan,local):
next: produce $$(KEY) $$(KEY) ; @echo new=[$^] [$+]
later: scan ; @echo old=[$<] [$^] [$+] [$|]
