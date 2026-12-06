private TOKEN := old
VISIBLE := public-old

define PATCH
$(DEST) += $(info hidden-rhs)next
VISIBLE += $(info public-rhs)more
endef

$(info global token=[$(TOKEN)]/$(flavor TOKEN))
.PHONY: all
all:
	@$(let DEST,TOKEN,$(eval $(value PATCH))$(info recipe token=[$(TOKEN)]/$(flavor TOKEN) visible=[$(VISIBLE)]/$(flavor VISIBLE))):
