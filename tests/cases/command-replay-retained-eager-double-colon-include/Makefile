.POSIX:
MAKEFLAGS += --no-print-directory
MAKEOVERRIDES :=
MAKE := ../bin/make
RETAIN = $(eval override MAKEFLAGS ?= $$(error conditional RHS ran))
APPLY = $(eval override undefine MARK)$(let FRAME,inside,$(eval include condition.mk))$(info target assignment target=[$@] mark=[$(MARK)]/$(origin MARK))
probe.out:: OBSERVED := $(APPLY)ready
$(info reader mark=[$(MARK)]/$(origin MARK))
all: probe.out
.PHONY: all
probe.out::
	@$(info recipe target=[$@] witness=[$(OBSERVED)] mark=[$(MARK)]/$(origin MARK))printf 'case=[%s] witness=[%s]\n' '$@' '$(OBSERVED)' > $@
