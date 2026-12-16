VPATH := inputs
GPATH := inputs
.SECONDEXPANSION:
KEY := scan
first: scan ; @:
next: scan
next: $$(info immediate=[$$<] [$$+]) $$(KEY) ; @echo visited=[$^] [$+]
last: scan ; @echo retained=[$<]
