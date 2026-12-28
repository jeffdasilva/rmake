$(shell touch -d @1600000000 x.config; touch -d @1600000001 x.source)
.DEFAULT_GOAL := all
.PHONY: all
.SECONDEXPANSION:
WORKER = $(file >>expanded,ready)simulated
$(info read [$(MAKE_RESTARTS)])
-include x.config
%.config: %.mid $$(WORKER)
	@printf 'READY := yes\n' >$@; touch -d @1600000003 $@
%.mid: %.source
	@$(file >started,ready)cp $< $@; touch -d @1600000002 $@
simulated: ; @touch -d @1600000002 $@
all: ; @echo goal $(READY)
