.DEFAULT_GOAL := all
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 child.mk peer.mk tail.mk; touch -d @1600000001 input)
endif
include driver.mk
include tail.mk
$(info read <$(MAKE_RESTARTS)> value=<$(VALUE)> effects=<$(strip $(file < seen))>)
ifeq ($(MAKE_RESTARTS),)
driver.mk: peer.mk
child.mk peer.mk &:: input
	@i=0; while test ! -f continued && test "$$i" -lt 150; do sleep .02; i=$$((i + 1)); done; if test -f continued; then echo owner-after-continuation >> seen; else echo owner-ran-first >> seen; fi; printf 'VALUE = new\n' > child.mk; touch -d @1600000000 child.mk
.PHONY: force
force:
tail.mk: force
	@echo initial-tail-command >> seen
	@echo tail-continuation >> seen; touch -d @1600000000 tail.mk; : > continued
endif
.PHONY: all
all: ; @:
