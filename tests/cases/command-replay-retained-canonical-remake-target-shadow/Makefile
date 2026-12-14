.POSIX:
MAKEOVERRIDES :=
$(info reader restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))
include generated.mk
generated.mk: MAKEFLAGS = --silent -- LOCAL_FLAG=target

.PHONY: all
all:
	@$(info goal restart=[$(MAKE_RESTARTS)] generated=[$(GEN)] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=goal
generated.mk:
	@$(eval override undefine MARK)$(eval MAKEFLAGS ?= $$(error retained MAKEFLAGS evaluated its unselected value))$(info remake restart=[$(MAKE_RESTARTS)] target=[$@] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=remake
	@printf 'GEN := yes\n' > generated.mk
