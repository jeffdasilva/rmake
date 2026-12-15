bridge: .SHELLSTATUS := original
override undefine .SHELLSTATUS
owner peer &: ; @$(shell :):
EDIT = $(eval owner: .SHELLSTATUS ?= $$(info unused)fallback)
caller: ; @$(info before=[$(origin .SHELLSTATUS)])$(eval bridge: CHECK := $$(EDIT))$(info after=[$(origin .SHELLSTATUS)]):
VIEW = $(info status=[$@|$(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)])
later: ; @$(eval owner: CHECK := $$(VIEW))$(eval peer: CHECK := $$(VIEW)):
