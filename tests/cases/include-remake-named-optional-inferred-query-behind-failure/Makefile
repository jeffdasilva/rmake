$(shell touch -d @1600000001 x.source)
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
-include x.config
%.config: partner .WAIT %.mid
	@cp $< $@
%.mid: %.source
	@$(file >started,ready)cp $< $@
partner: ; +@exit 3
all: ; @:
