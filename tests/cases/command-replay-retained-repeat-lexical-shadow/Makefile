.POSIX:
MAKEOVERRIDES :=
$(info reader restart=[$(MAKE_RESTARTS)] mark=[$(MARK)]/$(origin MARK))
include generated.mk

.PHONY: all
all:
	@$(let FRAME,local,$(eval override undefine MARK)$(eval MAKEFLAGS ?= $$(error repeated conditional expanded RHS))$(info first mark=[$(MARK)]/$(origin MARK) public=[$(findstring MAKEOVERRIDES,$(value MAKEFLAGS))] hidden=[$(findstring -*-command-variables-*-,$(value MAKEFLAGS))])$(let MAKEFLAGS,--silent -- LEX_FLAG=lexical,$(eval override undefine MARK)$(eval MAKEFLAGS ?= $$(error repeated conditional expanded RHS))$(info second mark=[$(MARK)]/$(origin MARK) public=[$(findstring MAKEOVERRIDES,$(value MAKEFLAGS))] hidden=[$(findstring -*-command-variables-*-,$(value MAKEFLAGS))])))$(info goal restart=[$(MAKE_RESTARTS)] generated=[$(GEN)] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=goal
generated.mk:
	@$(info remake restart=[$(MAKE_RESTARTS)] target=[$@] mark=[$(MARK)]/$(origin MARK) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG))$(MAKE) --no-print-directory -rR -f child.mk LABEL=remake
	@printf 'GEN := yes\n' > generated.mk
