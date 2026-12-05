PART := must-not-expand
override TOKEN := blocked
TOKEN :::= $(info rhs=[$(TOKEN)]/$(origin TOKEN))$(file >>rhs-runs,ran)$(eval override undefine TOKEN)replacement $$(PART)
$(info raw=[$(value TOKEN)] value=[$(TOKEN)]/$(origin TOKEN)/$(flavor TOKEN) runs=[$(file <rhs-runs)])
export TOKEN
.PHONY: all
all:
	@printf 'child=[%s]\n' "$$TOKEN"
