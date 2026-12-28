$(if $(MAKE_RESTARTS),,$(shell touch -d @1600000000 x.config; touch -d @1600000001 x.source))
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
include x.config
ifeq ($(MAKE_RESTARTS),)
%.config: %.mid .WAIT partner simulated
	@cp x.mid $@
%.mid: %.source
	@$(file >started,ready)cp $< $@
partner: ; +@for attempt in $$(seq 1 100); do test -e started && break; sleep 0.01; done; printf 'READY := new\n' >x.config; touch -d @1600000003 x.config; exit 3
simulated: ; @:
endif
all: ; @:
