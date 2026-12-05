override export TOKEN := blocked
.PHONY: probe next
probe: export TOKEN := local
probe:
	@$(eval export TOKEN += $$(eval override export TOKEN := held)$$(info suffix=[$$(TOKEN)])tail)$(info probe=[$(TOKEN)]):
next:
	@printf 'after make=[%s] shell=[%s]\n' '$(TOKEN)' "$$TOKEN"
