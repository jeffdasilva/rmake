.DEFAULT_GOAL := all
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 child.mk peer.mk; touch -d @1600000001 input; touch -d @1600000010 ceiling)
endif
include driver.mk
clocks = $(shell for f in peer.mk driver.mk; do if test "$$f" -nt ceiling; then printf ' touched'; else printf ' fixed'; fi; done)
$(info read [$(MAKE_RESTARTS)] [$(VALUE)] [$(MAKEFILE_LIST)] [$(strip $(clocks))] [$(strip $(file < seen))])
ifeq ($(MAKE_RESTARTS),)
driver.mk: peer.mk
	@printf 'driver\n' >> seen; touch -d @1600000008 driver.mk
child.mk peer.mk &: input .WAIT right
	@printf 'group:%s\n' '$@' >> seen; printf 'VALUE := new\n' > child.mk; touch -d @1600000007 child.mk peer.mk
right:
	@printf "right\n" >> seen
.PHONY: right
endif
.PHONY: all
all:
	@:
