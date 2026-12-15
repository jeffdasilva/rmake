.SECONDEXPANSION:
parent: X := owner
peer: X := sibling
VIEW = $(info now=[$@|$<|$^|$(.SHELLSTATUS)|$(X)])
READ = $(eval parent: CHECK := $$(info eager=[$$@|$$<|$$^|$$(.SHELLSTATUS)|$$(X)]))
parent peer &:: input ; @$(shell exit 7)$(VIEW):
parent peer &:: second child ; @$(VIEW):
input second: ; @:
child: ; @$(READ):
after: ; @$(READ):
