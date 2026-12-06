define PATCH
scoped: $(KEY) ?= $(info unexpected suppressed-rhs)wrong
visible: $(KEY) := $(info immediate-rhs=[$(TOKEN)]/$(origin TOKEN))immediate-$(TOKEN)
endef

$(let KEY TOKEN,TOKEN lexical,$(eval $(value PATCH))$(info frame=[$(TOKEN)]/$(origin TOKEN)))
ordinary: TOKEN ?= $(info ordinary-rhs)ordinary
.PHONY: all scoped visible ordinary
all: scoped visible ordinary
scoped visible ordinary: ; @$(info $@ token=[$(TOKEN)]/$(origin TOKEN)/$(flavor TOKEN)):
