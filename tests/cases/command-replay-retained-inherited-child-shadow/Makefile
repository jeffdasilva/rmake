MAKE := ../bin/make
INIT = $(eval override undefine MARK)$(eval MAKEFLAGS ?= $$(error parent condition evaluated RHS))$(info parent initialization target=[$@] mark=[$(MARK)]/$(origin MARK))
SECOND = $(eval override undefine MARK)$(eval MAKEFLAGS ?= $$(error child condition evaluated RHS))$(info child setter target=[$@] mark=[$(MARK)]/$(origin MARK) public=[$(findstring MAKEOVERRIDES,$(value MAKEFLAGS))] hidden=[$(findstring -*-command-variables-*-,$(value MAKEFLAGS))])
PHASE = child
.SECONDEXPANSION:
.PHONY: parent child all
child: MAKEFLAGS = --silent -- LOCAL_FLAG=child
all: parent
parent: MAKEFLAGS ?= $(error unselected parent flags)
parent: child
	@$(info parent recipe mark=[$(MARK)]/$(origin MARK)):

child:
	@$(SECOND)$(info child recipe mark=[$(MARK)]/$(origin MARK))$(MAKE) -rR --no-print-directory -f child.mk LABEL=goal
