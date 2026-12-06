private TOKEN := hidden-value
PUBLIC := visible-value
$(info before token=[$(value TOKEN)]/$(origin TOKEN) public=[$(value PUBLIC)]/$(origin PUBLIC))
local: CAP := $(info eager-before token=[$(TOKEN)]/$(origin TOKEN))$(eval export TOKEN PUBLIC)$(info eager-after token=[$(TOKEN)]/$(origin TOKEN) public=[$(PUBLIC)]/$(origin PUBLIC))ready
$(info after token=[$(value TOKEN)]/$(origin TOKEN) public=[$(value PUBLIC)]/$(origin PUBLIC))
.PHONY: all local
all: local
local: ; @$(info recipe cap=[$(CAP)] token=[$(TOKEN)]/$(origin TOKEN) public=[$(PUBLIC)]/$(origin PUBLIC)):
