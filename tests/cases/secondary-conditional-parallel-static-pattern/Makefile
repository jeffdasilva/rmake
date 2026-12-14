.SECONDEXPANSION:
private TOKEN := hidden
VISIBLE := public
foo.out: LOCAL := target-local

define CHECK
ifdef TOKEN
$(info condition=token)
else
$(info condition=hidden)
endif
ifdef LOCAL
$(info condition=local)
endif
ifdef VISIBLE
$(info condition=visible)
endif
endef

DEFERRED = $(let FRAME,lexical,$(eval $(value CHECK)))$(info secondary=$@ token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))
.PHONY: all
all: foo.out
foo.out: %.out: $$(DEFERRED)
	@$(info recipe=$@ token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL)):
