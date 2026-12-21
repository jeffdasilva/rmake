$(if $(MAKE_RESTARTS),,$(shell touch -d @1600000000 good.cfg bad.cfg; touch -d @1600000001 good.in bad.in))
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)] clock [$(shell test good.cfg -nt good.in && printf changed || printf old)])
include bad.cfg good.cfg
ifeq ($(MAKE_RESTARTS),)
good.cfg: good.in ; @$(file >>query.visits,expanded)
bad.cfg: bad.in ; @exit 3
endif
all: ; @:
