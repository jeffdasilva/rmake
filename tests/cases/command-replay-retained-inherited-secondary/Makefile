.POSIX:
MAKEFLAGS += --no-print-directory
MAKEOVERRIDES :=
MAKE := ../bin/make
INIT = $(eval override undefine MARK)$(eval MAKEFLAGS ?= $$(error parent condition evaluated RHS))$(info parent initialization target=[$@] mark=[$(MARK)]/$(origin MARK))
SECOND = $(eval override undefine MARK)$(eval MAKEFLAGS ?= $$(error child condition evaluated RHS))$(info child setter target=[$@] mark=[$(MARK)]/$(origin MARK) public=[$(findstring MAKEOVERRIDES,$(value MAKEFLAGS))] hidden=[$(findstring -*-command-variables-*-,$(value MAKEFLAGS))])
PHASE = child
.SECONDEXPANSION:
.PHONY: parent child all
all: parent
parent: $$(INIT) child
	@$(info parent recipe mark=[$(MARK)]/$(origin MARK)):
child: $$(SECOND)
child:
	@$(info child recipe mark=[$(MARK)]/$(origin MARK))$(MAKE) -rR --no-print-directory -f child.mk LABEL=goal
