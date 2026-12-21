.DEFAULT_GOAL := all
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 child.mk peer.mk tail1.mk tail2.mk; touch -d @1600000001 input)
endif
include driver.mk
include tail2.mk
-include tail1.mk
$(info pass [$(MAKE_RESTARTS)] value [$(VALUE)] order [$(strip $(file < seen))])
ifeq ($(MAKE_RESTARTS),)
driver.mk: peer.mk
child.mk peer.mk &:: input
	@echo owner >> seen; printf 'VALUE = new\n' > child.mk; touch -d @1600000007 child.mk
tail1.mk: peer.mk force1
	@echo tail1 >> seen; touch -d @1600000000 child.mk; false
tail2.mk: peer.mk force2 .WAIT tail1.mk
	@echo tail2 >> seen; touch -d @1600000000 tail2.mk
.PHONY: force1 force2
force1 force2:

endif
.PHONY: all
all: ; @:
