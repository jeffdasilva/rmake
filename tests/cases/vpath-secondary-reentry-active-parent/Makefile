VPATH := inputs
inputs/scan:
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,local):
next: $$(KEY) ; @echo new=[$<] [$^] [$+] [$|]
parent: first next scan ; @echo parent=[$^]
