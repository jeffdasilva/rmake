private TOKEN := hidden
VISIBLE := public
define CHECK
ifdef TOKEN
$(info condition=token)
else
$(info condition=hidden)
endif
ifdef LOCAL
$(info condition=local)
endif
ifndef ABSENT
$(info condition=absent)
endif
ifdef VISIBLE
$(info condition=visible)
endif
endef

export PAYLOAD = $(let TOKEN,lexical,$(eval $(value CHECK)))$(info payload token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))present
all: LOCAL := target-local
all:
	@printf 'recipe payload=[%s]\n' "$$PAYLOAD"
