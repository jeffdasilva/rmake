$(shell touch -d @1600000001 x.source)
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
-include x.config x.other
%.config %.other &: %.mid .WAIT partner
	@printf 'READY := yes\n' >$*.config; cp $*.config $*.other; touch -d @1600000003 $*.config $*.other
%.mid: %.source
	@printf ready >started; cp $< $@; touch -d @1600000002 $@
partner:
	@for attempt in $$(seq 1 100); do test -e started && break; sleep 0.01; done; test -e started || exit 3; touch -d @1600000002 $@
all: ; @echo goal $(READY)
