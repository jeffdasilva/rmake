.SECONDEXPANSION:
READ = $(eval parent: SEEN := $$(info head=[$$@|$$<|$$(.SHELLSTATUS)]))
parent peer &:: first ; @$(shell exit 7):
parent:: $$(READ) child ; @$(info later=[$@|$<|$(.SHELLSTATUS)]):
first: ; @:
child: ; @$(eval parent: STAMP := $$(shell exit 19))$(READ):
