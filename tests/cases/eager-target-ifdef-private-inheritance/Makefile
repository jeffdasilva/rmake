private TOKEN := inherited
define CHOOSE
ifdef TOKEN
BUFFER := present
else
BUFFER := hidden
endif
endef
plain: CAP := $(eval include part.mk)$(info plain physical=$(PHYSICAL) nested=$(BUFFER) origin=$(origin TOKEN))ready
matched: CAP := $(let TOKEN,local,$(eval include part.mk)$(info matched physical=$(PHYSICAL) nested=$(BUFFER) origin=$(origin TOKEN)))ready
empty: CAP := $(let TOKEN,,$(eval include part.mk)$(info empty physical=$(PHYSICAL) nested=$(BUFFER) origin=$(origin TOKEN)))ready
include part.mk
$(info global physical=$(PHYSICAL) nested=$(BUFFER) origin=$(origin TOKEN) sources=[$(MAKEFILE_LIST)])
.PHONY: all
all: ; @:
