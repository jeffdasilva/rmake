override TOKEN := blocked
TOKEN != $(info rhs=[$(TOKEN)]/$(origin TOKEN))$(eval override undefine TOKEN)printf 'ran\n' >> shell-runs; printf 'replacement\n'
$(info read=[$(TOKEN)]/$(origin TOKEN)/$(flavor TOKEN) status=[$(.SHELLSTATUS)] runs=[$(file <shell-runs)])
export TOKEN
.PHONY: all
all:
	@printf 'child=[%s]\n' "$$TOKEN"
