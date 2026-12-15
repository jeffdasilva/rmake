.SECONDEXPANSION:
parent:: first ; @$(shell exit 7):
parent peer &:: $$(shell exit 13) child ; @$(info later=[$@|$<|$(.SHELLSTATUS)]):
first: ; @:
child: ; @$(eval parent: STAMP := $$(shell exit 19)$$(info head=[$$@|$$<|$$(.SHELLSTATUS)])):
