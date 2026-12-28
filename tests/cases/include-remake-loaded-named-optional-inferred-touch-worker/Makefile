ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1600000000 x.config; touch -d @1600000001 x.source)
endif
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
-include x.config
%.config: %.mid partner
	@printf 'READY := yes\n' >$@; touch -d @1600000003 $@
%.mid: %.source
	@$(file >started,ready)cp $< $@; touch -d @1600000002 $@
partner:
	+@for attempt in $$(seq 1 100); do test x.mid -nt x.source && break; sleep 0.01; done; test x.mid -nt x.source || exit 3; touch -d @1600000002 $@
all: ; @echo goal $(READY)
