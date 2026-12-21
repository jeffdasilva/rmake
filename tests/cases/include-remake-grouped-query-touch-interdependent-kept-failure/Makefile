.DEFAULT_GOAL := all
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 child.mk peer.mk tail1.mk tail2.mk; touch -d @1599999999 middle.mk; touch -d @1600000001 input)
endif
include driver.mk
-include tail1.mk
include tail2.mk
$(info pass [$(MAKE_RESTARTS)] value [$(VALUE)] done [$(wildcard owner.done tail*.done)])
ifeq ($(MAKE_RESTARTS),)
driver.mk: peer.mk
child.mk peer.mk &:: input
	@: > owner.done; printf 'VALUE = new\n' > child.mk; touch -d @1600000007 child.mk
tail1.mk: peer.mk force1
	@{ if test -e owner.done; then printf 'owner-done\n'; else printf 'owner-live\n'; fi; } > tail1.done; touch -d @1600000000 child.mk; touch -d @1600000000 tail1.mk; false
tail2.mk: peer.mk force2 middle.mk
	@{ if test -e owner.done; then printf 'owner-done\n'; else printf 'owner-live\n'; fi; if test -e tail1.done; then printf 'tail1-done\n'; else printf 'tail1-live\n'; fi; } > tail2.done; touch -d @1600000000 tail2.mk
middle.mk: tail1.mk
.PHONY: all force1 force2
force1 force2:
endif
.PHONY: all
all: ; @:
