.DEFAULT_GOAL := all
$(shell touch -t 200001010000 loaded.mk && touch -t 200001020000 seed)
include loaded.mk
-include optional.mk
sinclude ./loaded.mk
loaded.mk: seed ; @$(file >>seen,loaded):
optional.mk: | loaded.mk ; @$(file >>seen,peer):
.PHONY: all
all: ; @$(file >>seen,goal):
