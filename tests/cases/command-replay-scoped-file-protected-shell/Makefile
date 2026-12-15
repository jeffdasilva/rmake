VIEW = $(info $@=[$(MARK)|$(origin MARK)|$(.SHELLSTATUS)])
parent:
	@$(eval MAKEOVERRIDES := MARK=after)$(eval MAKEFLAGS != printf %s --silent)$(VIEW):
later: ; @$(VIEW):
