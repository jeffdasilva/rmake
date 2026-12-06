define GENERATED
.PHONY: all
all: ; @printf "recipe=generated\n"
$(info HIGH=[$(MAKEFILE_LIST)])
endef
$(file >GNUmakefile,$(value GENERATED))
