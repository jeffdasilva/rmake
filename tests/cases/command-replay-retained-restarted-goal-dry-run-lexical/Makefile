empty :=
space := $(empty) $(empty)
.POSIX:
MAKEOVERRIDES :=
$(info reader restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))
MAKE := ../bin/make
include generated.mk

.PHONY: all
all:
	@$(eval override undefine MARK)$(let MAKEFLAGS,--silent -- LEX_FLAG=lexical,$(eval MAKEFLAGS ?= $$(error retained MAKEFLAGS evaluated its unselected value)))$(info goal restart=[$(MAKE_RESTARTS)] generated=[$(GEN)] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=goal
generated.mk:
	@$(info remake restart=[$(MAKE_RESTARTS)] target=[$@] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=remake
	@printf 'GEN := yes\n' > generated.mk
