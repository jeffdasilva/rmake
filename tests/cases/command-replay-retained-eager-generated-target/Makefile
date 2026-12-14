MAKE := ../bin/make
RETAIN = $(eval MAKEFLAGS ?= $$(error conditional RHS ran))
APPLY = $(eval override undefine MARK)$(let FRAME,inside,$(RETAIN))$(info target assignment target=[$@] mark=[$(MARK)]/$(origin MARK))
$(eval probe.out: OBSERVED := $$(APPLY)ready)
$(info reader mark=[$(MARK)]/$(origin MARK))
all: probe.out
.PHONY: all
probe.out:
	@$(info recipe target=[$@] witness=[$(OBSERVED)] mark=[$(MARK)]/$(origin MARK))printf 'case=[%s] witness=[%s]\n' '$@' '$(OBSERVED)' > $@
