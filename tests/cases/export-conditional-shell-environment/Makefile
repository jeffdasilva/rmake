private TOKEN := hidden
VISIBLE := public

export PAYLOAD = $(let FRAME,lexical,$(eval include outer.mk))$(info payload token=[$(TOKEN)]/$(origin TOKEN) local=[$(LOCAL)]/$(origin LOCAL))present
all: LOCAL := target-local
all:
	@$(info captured=[$(shell printf 'shell %s' "$$PAYLOAD")]):
