VPATH := inputs/
GPATH := inputs/
inputs/scan:
.SECONDEXPANSION:
KEY := scan
first: scan ; @:
produce: ; @$(file >scan,created):
later: scan ; @echo old=[$<] [$^] [$+] [$|]
untouched: scan
next: produce $$(KEY) $$(KEY) ; @echo fresh=[$<] [$^] [$+] [$|]
both: first next later ; @:
