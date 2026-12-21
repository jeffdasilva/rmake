$(shell touch -d @1600000000 x.config; touch -d @1600000001 x.source; touch -d @1600000001 partner)
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
include x.config
%.config: %.mid .WAIT partner simulated
	@cp $< $@
%.mid: %.source
	@$(file >started,ready)cp $< $@
partner: ; +@exit 1
simulated: ; @:
all: ; @:
