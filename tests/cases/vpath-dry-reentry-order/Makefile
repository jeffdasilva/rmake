VPATH := inputs/
GPATH := inputs/
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,created):
later: scan ; @echo old=[$<] [$^] [$+] [$|]
untouched: scan
next: | $$(KEY) ; @echo fresh=[$<] [$^] [$+] [$|]
both: first next later ; @:
