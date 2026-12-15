owner: private .SHELLSTATUS := saved
owner peer &:
	@$(shell :)$(eval owner: override .SHELLSTATUS += active)$(info owner=[$(.SHELLSTATUS)]):
VIEW = $(info status=[$@|$(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)])
later: ; @$(eval owner: CHECK := $$(VIEW))$(eval peer: CHECK := $$(VIEW)):
