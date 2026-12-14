private TOKEN := hidden
VISIBLE := public
all: LOCAL := target-local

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

DEFERRED = $(eval $(value CHECK))$(info expanded=$@ token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))
.PHONY: all
all::
	@$(DEFERRED)$(info recipe=$@ token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL)):
all::
	@$(DEFERRED)$(info recipe=$@ token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL)):
