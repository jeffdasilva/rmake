VPATH := inputs
GPATH := inputs
inputs/scan:
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,local):
next: | scan
next: $$(KEY) ; @echo new=[$<] [$^] [$+] [$|]
later: scan ; @echo old=[$<] [$^] [$+] [$|]
