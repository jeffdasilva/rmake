.DEFAULT_GOAL := all
include driver.mk
include first.mk second.mk
$(info read <$(MAKE_RESTARTS)> value=<$(VALUE)> seen=<$(strip $(file < seen))>)
ifeq ($(MAKE_RESTARTS),)
driver.mk: peer.mk
child.mk peer.mk &:: input
	@echo owner >> seen
.PHONY: input first-force second-force
input:
first.mk: peer.mk first-force
	@sh worker.sh first
second.mk: peer.mk second-force
	@sh worker.sh second
endif
.PHONY: all
all: ; @:
