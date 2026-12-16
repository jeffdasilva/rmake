VPATH := inputs
.SECONDEXPANSION:
KEY := scan
writer: ; @$(file >scan,local):
next: $$(KEY) ; @echo new=[$<] [$^] [$+] [$|]
later: scan ; @echo old=[$<] [$^] [$+] [$|]
