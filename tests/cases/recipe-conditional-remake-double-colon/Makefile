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

DEFERRED = $(let FRAME,lexical,$(eval $(value CHECK)))$(info expansion target=[$@] token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))
include generated.mk
generated.mk: LOCAL := target-local
generated.mk:: source.in
	@$(DEFERRED):
	@printf 'GENERATED := double\n' > generated.mk
generated.mk:: other.in
$(info reading restart=[$(MAKE_RESTARTS)] generated=[$(GENERATED)])
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] generated=[$(GENERATED)] token=[$(TOKEN)]/$(origin TOKEN)):
