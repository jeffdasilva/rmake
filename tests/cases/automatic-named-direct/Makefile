EDIT = $(eval owner: @ += $$(info effect=[$$@|$$<])tail)
owner: seed ; @:
seed: ; @:
caller: ; @$(EDIT)$(info resumed=[$@]):
later: ; @$(eval owner: READ := $$(info final=[$$@|$$(origin @)|$$(flavor @)])):
