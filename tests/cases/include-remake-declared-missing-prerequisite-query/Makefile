$(shell touch -d @1600000000 x.config one.cfg; touch -d @1600000001 x.source)
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
include one.cfg x.config
one.cfg: ready ; @:
ready: ; @$(file >>ready-expanded,seen):
%.config: %.mid .WAIT partner simulated
	@cp x.mid $@
%.mid: %.source
	@$(file >started,ready)cp $< $@
partner: ; +@for attempt in $$(seq 1 100); do test -e started && break; sleep 0.01; done; exit 3
simulated: ; @:
all: ; @:
