empty :=
space := $(empty) $(empty)
MAKEOVERRIDES = $(file >>alias.txt,alias target=[$@] mark=[$(MARK)]/$(origin MARK))MARK=from-alias SIDE=$(subst $(space),_,$(origin MARK))
$(info reader restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))
MAKE := ../bin/make
include generated.mk

.PHONY: all
all:
	@$(eval override undefine MARK)$(eval override MAKEFLAGS ?= $$(error retained MAKEFLAGS evaluated its unselected value))$(info goal restart=[$(MAKE_RESTARTS)] generated=[$(GEN)] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=goal
generated.mk:
	@$(info remake restart=[$(MAKE_RESTARTS)] target=[$@] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=remake
	@printf 'GEN := yes\n' > generated.mk
