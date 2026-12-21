$(if $(MAKE_RESTARTS),,$(shell touch -d @1600000000 good.cfg bad.cfg other.cfg; touch -d @1600000001 good.in bad.in))
.DEFAULT_GOAL := ordinary
.PHONY: ordinary
$(info reading [$(MAKE_RESTARTS)])
-include bad.cfg
include good.cfg
include other.cfg
ifeq ($(MAKE_RESTARTS),)
good.cfg: ROLE := named
other.cfg: ROLE := sibling
other.cfg good.cfg &: good.in ; @$(file >>expansions,$@=$(ROLE))printf '%s\n' '$@=$(ROLE)' >> commands
bad.cfg: absent ; @:
endif
ordinary: ; +@printf '%s\n' ordinary >> commands
