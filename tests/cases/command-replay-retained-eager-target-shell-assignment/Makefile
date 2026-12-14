MAKEOVERRIDES = $(file >>alias.txt,alias owner=[$@] mark=[$(MARK)]/$(origin MARK))MARK=from-alias
MAKE := ../bin/make
RETAIN = $(eval override MAKEFLAGS ?= $$(error conditional RHS ran))
APPLY = $(eval override undefine MARK)$(RETAIN)$(info target assignment target=[$@] mark=[$(MARK)]/$(origin MARK))
probe.out: OBSERVED != $(APPLY)printf 'ready\n'
$(info reader mark=[$(MARK)]/$(origin MARK))
all: probe.out
.PHONY: all
probe.out:
	@$(info recipe target=[$@] witness=[$(OBSERVED)] mark=[$(MARK)]/$(origin MARK))printf 'case=[%s] witness=[%s]\n' '$@' '$(OBSERVED)' > $@
