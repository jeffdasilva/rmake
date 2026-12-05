.RECIPEPREFIX := >
$(info reader)
define $(info header-name)$(eval .RECIPEPREFIX :=)BODY
	endef
endef tail
$(info body=[$(value BODY)])
not a rule
