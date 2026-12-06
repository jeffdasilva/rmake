.SECONDEXPANSION:
private TOKEN := hidden
VISIBLE := public

define CHECK
ifdef TOKEN
$(info unexpected inherited-token branch)
else
$(info secondary-private=hidden)
endif
ifdef VISIBLE
$(info secondary-public=visible)
endif
endef

define CHECK_SAME
ifdef TOKEN
$(info secondary-lexical=visible)
else
$(info unexpected missing-lexical-token branch)
endif
endef

DEFERRED = $(let FRAME,local,$(eval $(value CHECK))$(info frame=[$(FRAME)] token=[$(TOKEN)]/$(origin TOKEN)))$(let TOKEN,local,$(eval $(value CHECK_SAME)))
.PHONY: all
all: $$(DEFERRED)
	@$(info recipe token=[$(TOKEN)]/$(origin TOKEN)):
