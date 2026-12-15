all: sibling parent
sibling: ; @printf '%s\n' complete > $@
parent peer &:: first ; @:
parent peer &:: second ; @$(eval parent: SEEN := $$(info read=[$$@|$$<|$$^])):
first second: ; @:
