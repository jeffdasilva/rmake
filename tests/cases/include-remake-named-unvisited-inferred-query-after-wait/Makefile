$(shell touch -d @1600000000 x.config; touch -d @1600000001 x.source)
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
include x.config
%.config: simulated .WAIT partner %.mid
	@cp $< $@
%.mid: %.source
	@$(file >started,ready)cp $< $@
partner: ; +@exit 3
simulated: ; @:
all: ; @:
