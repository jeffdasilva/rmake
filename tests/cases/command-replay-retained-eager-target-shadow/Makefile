.POSIX:
MAKEFLAGS += --no-print-directory
MAKEOVERRIDES :=
MAKE := ../bin/make
RETAIN = $(eval MAKEFLAGS ?= $$(error conditional RHS ran))
APPLY = $(eval override undefine MARK)$(RETAIN)$(info target assignment target=[$@] mark=[$(MARK)]/$(origin MARK))
probe.out: MAKEFLAGS = --silent -- LOCAL_FLAG=target
probe.out: OBSERVED := before
probe.out: OBSERVED += $(APPLY)ready
$(info reader mark=[$(MARK)]/$(origin MARK))
all: probe.out
.PHONY: all
probe.out:
	@$(info recipe target=[$@] witness=[$(OBSERVED)] mark=[$(MARK)]/$(origin MARK))printf 'case=[%s] witness=[%s]\n' '$@' '$(OBSERVED)' > $@
