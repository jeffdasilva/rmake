private TOKEN := private
all: LOCAL := local
.SHELLFLAGS = $(let FRAME,lexical,$(eval $(value CHECK)))-c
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
	@$(info func=$(shell printf child)):
