$(info preload=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
define GENERATED
.PHONY: all
all: ; @printf "upper\n"
$(info upper=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)])
endef
GNUmakefile: ; @$(file >$@,$(value GENERATED)):
endif
