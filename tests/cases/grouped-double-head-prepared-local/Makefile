.SECONDEXPANSION:
parent: X := owner
peer: X := sibling
VIEW = $(info now=[$@|$<|$^|$(.SHELLSTATUS)|$(X)])
READ = $(eval parent: CHECK := $$(info eager=[$$@|$$<|$$^|$$(.SHELLSTATUS)|$$(X)]))
WRITE = $(eval parent: STAMP := $$(shell exit 19))
parent peer &:: input ; @$(shell exit 7)$(VIEW):
parent peer &:: $$(shell exit 13) second child ; @$(VIEW):
input second: ; @:
child: ; @$(VIEW)$(WRITE)$(READ)$(VIEW):
after: ; @$(READ):
