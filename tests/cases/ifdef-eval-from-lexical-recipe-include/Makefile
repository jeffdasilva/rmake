private TOKEN := private-value
define DECIDE
ifdef TOKEN
BUFFER_RESULT := present
else
BUFFER_RESULT := hidden
endif
endef
.PHONY: all ordinary matched
all: ordinary matched
ordinary:
	@$(let FRAME,unrelated,$(eval include child.mk))$(info ordinary physical=$(PHYSICAL_RESULT) nested=$(BUFFER_RESULT) files=[$(MAKEFILE_LIST)]):
matched:
	@$(let TOKEN,lexical,$(eval include child.mk))$(info matched physical=$(PHYSICAL_RESULT) nested=$(BUFFER_RESULT) files=[$(MAKEFILE_LIST)]):
