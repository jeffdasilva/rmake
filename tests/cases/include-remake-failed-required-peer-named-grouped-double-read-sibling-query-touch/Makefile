$(if $(MAKE_RESTARTS),,$(shell touch -d @1600000000 good.cfg bad.cfg other.cfg; touch -d @1600000001 good.in bad.in))
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)] clock [$(shell test good.cfg -nt good.in && printf changed || printf old)] peer [$(shell test other.cfg -nt good.in && printf changed || printf old)])
include good.cfg bad.cfg other.cfg
$(info loaded [$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
good.cfg other.cfg &:: good.in ; @:
bad.cfg: bad.in ; @exit 3
endif
all: ; @:
