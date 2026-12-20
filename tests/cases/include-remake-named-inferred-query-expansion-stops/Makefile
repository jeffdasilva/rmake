$(shell touch -d @1600000000 x.config; touch -d @1600000001 x.source partner)
.DEFAULT_GOAL := all
.PHONY: all
include x.config
%.config: %.broken %.later partner simulated
	@cp $< $@
%.broken: %.source
	@$(error deferred expansion stopped):
%.later: %.source
	@$(file >late,yes)cp $< $@
partner: ; +@exit 1
simulated: ; @:
all: ; @:
