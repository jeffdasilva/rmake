private TOKEN := hidden
VISIBLE := public

DEFERRED = $(let FRAME,lexical,$(eval include outer.mk))$(info expansion target=[$@] token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))
include generated.mk companion.mk
generated.mk: LOCAL := target-local
generated.mk:
	@$(DEFERRED):
	@printf 'GENERATED := yes\n' > generated.mk
companion.mk:
	@printf 'COMPANION := yes\n' > companion.mk
$(info reading restart=[$(MAKE_RESTARTS)] generated=[$(GENERATED)] companion=[$(COMPANION)])
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] generated=[$(GENERATED)] token=[$(TOKEN)]/$(origin TOKEN)):
