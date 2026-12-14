private TOKEN := hidden
VISIBLE := public

export PAYLOAD = $(info export=begin)$(let FRAME,lexical,$(eval include outer.mk))$(info export=end published=[$(PUBLISHED)])phase-$(PUBLISHED)
all: LOCAL := target-local
all:
	@$(info recipe=expand)$(MAKE) --no-print-directory -f child.mk
	@$(info ready=[$(PUBLISHED)]):
