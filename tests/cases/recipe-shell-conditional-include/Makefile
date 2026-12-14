private TOKEN := private
all: LOCAL := local
SHELL = $(let FRAME,lexical,$(eval include read.mk))/bin/sh
define CHECK
ifdef TOKEN
$(info token=visible)
else
$(info token=hidden)
endif
ifdef LOCAL
$(info local=visible)
endif
endef
.PHONY: all
all:
	@$(info func=$(shell printf child))printf '%s\n' recipe
