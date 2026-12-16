VPATH := inputs
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,local):
next: inputs/scan $$(KEY) ; @echo new=[$^]
later: scan ; @echo old=[$<] [$^] [$+] [$|]
