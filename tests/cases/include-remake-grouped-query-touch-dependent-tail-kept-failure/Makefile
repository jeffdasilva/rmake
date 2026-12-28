.DEFAULT_GOAL := all
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 child.mk peer.mk; touch -d @1600000001 input)
endif
include driver.mk
include tail.mk
$(info read <$(MAKE_RESTARTS)> value=<$(VALUE)> files=<$(MAKEFILE_LIST)> seen=<$(strip $(file < seen))> clock=<$(shell test child.mk -nt input && printf newer || printf original)>)
ifeq ($(MAKE_RESTARTS),)
driver.mk: peer.mk
child.mk peer.mk &:: input
	@printf 'group:%s\n' '$@' >> seen; printf 'VALUE = new\n' > child.mk; touch -d @1600000007 child.mk; touch -d @1600000000 peer.mk
.PHONY: tail-force
tail-force:
tail.mk: peer.mk tail-force
	@printf 'tail\n' >> seen; touch -d @1600000000 child.mk; false
endif
.PHONY: all
all: ; @:
