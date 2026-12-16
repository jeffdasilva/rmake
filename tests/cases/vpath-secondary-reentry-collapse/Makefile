VPATH := inputs
inputs/scan:
.SECONDEXPANSION:
KEY := scan
first: scan ; @:
next: scan
next: $$(KEY) ; @echo new=[$<] [$^] [$+] [$|]
later: scan ; @echo old=[$<] [$^] [$+] [$|]
