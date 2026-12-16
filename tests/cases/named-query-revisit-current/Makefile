.DEFAULT_GOAL := all
$(shell touch -t 200001010000 loaded.mk && touch -t 199912310000 seed)
include loaded.mk
-include optional.mk
-include loaded.mk
loaded.mk: seed ; @$(file >>seen,loaded):
optional.mk: | loaded.mk ; @$(file >>seen,peer):
.PHONY: all
all: ; @$(file >>seen,goal):
