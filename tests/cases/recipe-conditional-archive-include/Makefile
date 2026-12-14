private TOKEN := hidden
VISIBLE := public
sample.a(member.o): LOCAL := target-local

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

DEFERRED = $(let FRAME,lexical,$(eval include flags.mk))$(info expanded=$@ token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))
.PHONY: all
all: sample.a(member.o)
sample.a(member.o):
	@$(DEFERRED)$(info recipe=$@ token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL)):
