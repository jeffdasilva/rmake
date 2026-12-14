.POSIX:
MAKEFLAGS += --no-print-directory
MAKEOVERRIDES :=
MAKE := ../bin/make
FIRST = $(eval override undefine MARK)$(eval override MAKEFLAGS ?= $$(error first retained flags evaluated RHS))$(info first target=[$@] mark=[$(MARK)]/$(origin MARK))
NEXT = $(eval override undefine MARK)$(eval override MAKEFLAGS ?= $$(error second retained flags evaluated RHS))$(info second target=[$@] mark=[$(MARK)]/$(origin MARK))
DIRECT = $(FIRST)$(NEXT)
SELECT = $(let FRAME,inside,$(FIRST)$(eval include second.mk))
.SECONDEXPANSION:
all: item.out
%.out: $$(SELECT)
	@$(info implicit recipe target=[$@] mark=[$(MARK)]/$(origin MARK))printf 'built\n' > $@
.PHONY: all
