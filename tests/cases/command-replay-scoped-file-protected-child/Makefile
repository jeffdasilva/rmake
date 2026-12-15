VIEW = $(info $@=[$(MARK)|$(origin MARK)])
parent:
	@$(eval MAKEOVERRIDES := MARK=live)$(eval MAKEFLAGS += --silent)$(VIEW)$(MAKE) --no-print-directory child
child later: ; @$(VIEW):
