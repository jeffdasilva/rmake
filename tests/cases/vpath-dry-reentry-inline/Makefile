VPATH := inputs/
spare: inputs/scan
.SECONDEXPANSION:
KEY = $(file >scan,created)scan
first: scan ; @:
later: scan ; @echo old=[$<] [$^] [$+] [$|]
untouched: scan
next: $$(KEY) inputs/scan ; @echo fresh=[$<] [$^] [$+] [$|]
both: first next later ; @:
