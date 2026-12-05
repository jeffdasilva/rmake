.PHONY:: earlier
$(eval .PHONY:: .EXPORT_ALL_VARIABLES)
%.stage: TOKEN := staged
hide = $(eval unexport TOKEN)
all: check.stage
check.stage:
	@$(info before=[$(shell printf '%s' "$$TOKEN")])$(eval $(hide))$(info make=[$(TOKEN)])printf 'after=[%s]\n' "$$TOKEN"
