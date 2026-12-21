$(if $(MAKE_RESTARTS),,$(shell touch -d @1600000000 good.cfg bad.cfg other.cfg; touch -d @1600000001 good.in bad.in))
.DEFAULT_GOAL := all
.PHONY: all
$(info reading [$(MAKE_RESTARTS)])
-include bad.cfg
include good.cfg
.SECONDEXPANSION:
good.cfg: INPUT := good.in
good.cfg other.cfg &:: $$(file >>query.edges,$$@=$$(INPUT)) $$(INPUT) ; @$(file >query.ready,$@)printf 'recipe\n' >> named.commands
bad.cfg: bad.in
	@for attempt in $$(seq 1 100); do test -e query.ready && break; sleep 0.01; done; \
	if test -e query.ready; then echo after > worker.order; else echo before > worker.order; fi; exit 3
all: ; @:
