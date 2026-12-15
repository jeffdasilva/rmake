bridge: @ := before
override undefine @
EDIT = $(eval owner: @ != printf '%s' '$$(info before=[$$@])value')
ACTION = $(eval bridge: CHECK := $$(EDIT))
owner: seed ; @:
seed: ; @:
caller: ; @$(ACTION):
later: ; @$(eval owner: READ := $$(info final=[$$@|$$(origin @)|$$(.SHELLSTATUS)])):
