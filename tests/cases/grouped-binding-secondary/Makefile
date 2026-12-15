.SECONDEXPANSION:
owner peer &: seed ; @$(shell :):
seed: ; @:
EDIT = $(eval owner: override .SHELLSTATUS += $$(info before=[$$@|$$(.SHELLSTATUS)])seen)
caller: $$(EDIT) ; @:
VIEW = $(info status=[$@|$(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)])
later: ; @$(eval owner: CHECK := $$(VIEW))$(eval peer: CHECK := $$(VIEW)):
