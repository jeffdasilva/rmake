.DEFAULT_GOAL := all
ifeq ($(MAKE_RESTARTS),)
watched.mk: ; @:
include boot.mk
boot.mk: ; @printf 'BOOT := ready\n' >boot.mk; touch -d @1600000003 boot.mk; rm -f watched.mk
else
-include watched.mk
$(file >watched.mk,VALUE := recreated)
endif
$(info read[$(MAKE_RESTARTS)]:[$(MAKEFILE_LIST)])
all: ; @printf 'value=%s sources=[%s]\n' '$(VALUE)' '$(MAKEFILE_LIST)'
