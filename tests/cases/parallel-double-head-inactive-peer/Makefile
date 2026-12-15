parent: X := main
peer: X := sibling
parent peer &:: first ; @:
parent peer &:: reader ; @:
first: ; @:
reader: ; @$(eval peer: SEEN := $$(info peer=[$$@|$$<|$$(X)])):
