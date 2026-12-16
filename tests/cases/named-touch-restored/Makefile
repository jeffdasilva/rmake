ifeq ($(MAKE_RESTARTS),)
$(file >loaded.mk,VALUE := original)
$(shell touch -t 200001010000 loaded.mk && touch -t 200001020000 seed)
endif
-include optional.mk
include loaded.mk
$(info read=[$(MAKE_RESTARTS)] value=[$(VALUE)])
$(file >>seen,read-$(MAKE_RESTARTS))
ifeq ($(MAKE_RESTARTS),)
loaded.mk: seed ; @$(file >>seen,loaded)/usr/bin/printf "VALUE := new\n" >$@
optional.mk: | loaded.mk ; @$(file >>seen,peer)touch -t 200001010000 loaded.mk
endif
.PHONY: all
all: ; @$(file >>seen,goal):
