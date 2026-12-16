VPATH := inputs/
inputs/scan:
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,created):
later: scan ; @echo old=[$<] [$^] [$+] [$|]
untouched: scan
next: scan
next: $$(info immediate=[$$<] [$$^] [$$+]) $$(KEY) ; @echo fresh=[$<] [$^] [$+] [$|]
both: first next later ; @:
