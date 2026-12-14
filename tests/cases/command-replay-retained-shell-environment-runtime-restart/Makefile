empty :=
space := $(empty) $(empty)
.POSIX:
MAKEOVERRIDES :=
$(info read restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))
MAKE := ../bin/make
include generated.mk
RETAIN = $(eval MAKEFLAGS ?= $$(error retained flags evaluated its unselected value))
APPLY = $(eval override undefine MARK)$(info site before target=[$@] mark=[$(MARK)]/$(origin MARK))$(let FRAME,inside,$(eval include conditional.mk))$(info site after target=[$@] mark=[$(MARK)]/$(origin MARK))
SITE = $(if $(filter all,$@),$(APPLY))
export WITNESS = $(if $(filter shell-function,$(PHASE)),$(SITE))witness-$(MARK)
.PHONY: all
all:
	@$(info goal before restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))$(eval PHASE := shell-function)$(info function result=[$(shell printf '%s/%s' "$$MARK" "$$WITNESS")])$(eval PHASE := recipe)printf 'goal=[%s] shell_mark=[%s] local=[%s] exported=[%s]\n' '$(GEN)' "$$MARK" "$$LOCAL_FLAG" "$$WITNESS" > goal-shell.txt
	@$(info goal after restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))$(MAKE) -rR --no-print-directory -f child.mk LABEL=goal

generated.mk:
	@$(info remake before restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))printf 'GEN := yes\n' > generated.mk
	@$(info remake after restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))$(MAKE) -rR --no-print-directory -f child.mk LABEL=remake
