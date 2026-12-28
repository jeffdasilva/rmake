$(if $(MAKE_RESTARTS),,$(shell touch -d @1600000000 good.cfg bad.cfg other.cfg; touch -d @1600000001 good.in bad.in))
.DEFAULT_GOAL := all
.PHONY: all
$(info reading [$(MAKE_RESTARTS)] clock [$(shell test good.cfg -nt good.in && printf changed || printf old)])
include other.cfg
include good.cfg
-include bad.cfg
ifeq ($(MAKE_RESTARTS),)
good.cfg other.cfg &:: good.in ; @touch good.cfg; touch -d @1600000000 good.cfg
bad.cfg: bad.in ; @exit 3
endif
all: ; @echo made
