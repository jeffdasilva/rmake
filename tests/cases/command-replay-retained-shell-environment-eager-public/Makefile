MAKEOVERRIDES = $(file >>alias.txt,alias target=[$@] mark=[$(MARK)]/$(origin MARK))MARK=from-alias
MAKE := ../bin/make
RUN_REPLAY = $(eval override undefine MARK)$(info export before flags=[$(value MAKEFLAGS)] mark=[$(MARK)]/$(origin MARK))$(eval MAKEFLAGS ?= $$(error suppressed flags RHS ran))$(info export after flags=[$(value MAKEFLAGS)] mark=[$(MARK)]/$(origin MARK))
export WITNESS = $(if $(filter observe,$(PHASE)),$(RUN_REPLAY))witness-$(MARK)
PHASE = observe

RESULT := $(shell printf '%s/%s' "$$MARK" "$$WITNESS")
$(info result=[$(RESULT)])
PHASE = clear
$(info reader after mark=[$(MARK)]/$(origin MARK))
all:
	@printf 'goal %s/%s\n' "$$MARK" "$$WITNESS" > goal-shell.txt
