private TOKEN := hidden
VISIBLE := public

DEFERRED = $(let FRAME,lexical,$(eval include outer.mk))$(info expansion target=[$@] token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))
include generated.mk
generated.mk: LOCAL := target-local
%.mk: %.in
	@$(DEFERRED):
	@printf 'GENERATED := implicit\n' > $@
$(info reading restart=[$(MAKE_RESTARTS)] generated=[$(GENERATED)])
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] generated=[$(GENERATED)] token=[$(TOKEN)]/$(origin TOKEN)):
