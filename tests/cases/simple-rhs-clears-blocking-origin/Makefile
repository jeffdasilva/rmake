override TOKEN := blocked
TOKEN := $(info rhs=[$(TOKEN)]/$(origin TOKEN))$(eval override undefine TOKEN)replacement
$(info read=[$(TOKEN)]/$(origin TOKEN)/$(flavor TOKEN))
export TOKEN
.PHONY: all
all:
	@printf 'child=[%s]\n' "$$TOKEN"
