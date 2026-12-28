$(shell touch -d @1600000000 good.cfg bad.cfg other.cfg; touch -d @1600000001 good.in bad.in)
.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
include good.cfg
-include bad.cfg
include other.cfg
good.cfg other.cfg &:: good.in ; @$(file >>query.visits,$@)printf '%s\n' '$@' >>query.commands
bad.cfg: bad.in ; @exit 3
all: ; @:
