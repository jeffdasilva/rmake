$(if $(MAKE_RESTARTS),,$(shell touch -d @1600000000 x.config one.cfg; touch -d @1600000001 x.source; touch -d @1600000001 ready))
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
include x.config one.cfg
ifeq ($(MAKE_RESTARTS),)
one.cfg: ready ; @:
ready: ; @:
%.config: %.mid .WAIT partner simulated
	@cp x.mid $@
%.mid: %.source
	@$(file >started,ready)cp $< $@
partner: ; +@for attempt in $$(seq 1 100); do test x.mid -nt x.source && break; sleep 0.01; done; exit 3
simulated: ; @:
endif
all: ; @:
