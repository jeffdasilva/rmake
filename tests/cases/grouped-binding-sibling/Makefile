.SECONDEXPANSION:
PROBE = $(shell :)
owner: $$(PROBE)
owner peer &: ; @$(shell :):
caller: ; @$(eval owner: override .SHELLSTATUS := updated):
VIEW = $(info status=[$@|$(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)])
later: ; @$(eval owner: CHECK := $$(VIEW))$(eval peer: CHECK := $$(VIEW)):
