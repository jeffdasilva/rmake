.POSIX:
VIEW = $(info $@=[$(MARK)|$(origin MARK)])
parent:
	@$(eval override undefine MARK)$(eval MAKEOVERRIDES := MARK=public)$(eval MAKEFLAGS := --silent)$(VIEW):
later: ; @$(VIEW):
