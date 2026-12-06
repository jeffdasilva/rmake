private TOKEN := hidden-old
PUBLIC := visible-old
local: CAP := $(eval TOKEN += $$(info hidden-rhs)hidden-new)$(eval PUBLIC += $$(info public-rhs)visible-new)$(info eager token=[$(TOKEN)]/$(origin TOKEN) public=[$(PUBLIC)]/$(flavor PUBLIC))ready
$(info top raw=[$(value TOKEN)]/$(flavor TOKEN))
$(info top value=[$(TOKEN)])
.PHONY: all local
all: local
local: ; @$(info recipe cap=[$(CAP)] token=[$(TOKEN)]/$(origin TOKEN)):
