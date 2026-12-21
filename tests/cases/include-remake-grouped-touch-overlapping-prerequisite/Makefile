.DEFAULT_GOAL := all
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 child.mk peer.mk tail.mk; touch -d @1600000001 input)
endif
include driver.mk
include tail.mk
$(info read <$(MAKE_RESTARTS)> value=<$(VALUE)> seen=<$(strip $(file < seen))>)
ifeq ($(MAKE_RESTARTS),)
driver.mk: peer.mk
child.mk peer.mk &:: input
	@attempt=0; while test ! -f worker-ready && test "$$attempt" -lt 150; do sleep .02; attempt=$$((attempt + 1)); done; if test -f worker-ready; then echo overlapping-owner >> seen; else echo early-owner >> seen; fi; printf 'VALUE = new\n' > child.mk; touch -d @1600000000 child.mk
.PHONY: worker
worker:
	@echo worker >> seen; : > worker-ready
tail.mk: peer.mk worker
	@echo tail >> seen; touch -d @1600000000 tail.mk
endif
.PHONY: all
all: ; @:
