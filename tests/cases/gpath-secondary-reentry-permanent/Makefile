VPATH := inputs
GPATH := inputs
inputs/scan:
.SECONDEXPANSION:
KEY := scan
first: scan ; @$(file >scan,local):
next: scan
next: $$(info before=[$$<] [$$^] [$$+]) $$(KEY) ; @echo after=[$<] [$^] [$+]
later: scan ; @echo old=[$<] [$^] [$+] [$|]
