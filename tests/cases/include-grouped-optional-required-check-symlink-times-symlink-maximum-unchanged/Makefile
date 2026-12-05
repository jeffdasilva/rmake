ifeq ($(MAKE_RESTARTS),)
$(shell python3 clock.py init 1)
endif
$(info READ:$(MAKE_RESTARTS))
.DEFAULT_GOAL := all
.PHONY: all force
all: ; @$(file >>seen,goal)echo ALL:$(MAKE_RESTARTS); cat seen; python3 clock.py show
-include owner.mk
include peer.mk
include third.mk
ifeq ($(MAKE_RESTARTS),)
owner.mk peer.mk &: force ; @$(file >>seen,group:$@)python3 clock.py advance-backing; false
third.mk: force ; @$(file >>seen,third):
endif
