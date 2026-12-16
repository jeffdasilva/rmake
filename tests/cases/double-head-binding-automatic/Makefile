parent:: first first | stamp ; @:
parent:: second
	@$(eval parent: @ += $$(file >seen,head=[$$@|$$<|$$^|$$+|$$||$$(origin @)])tail)cat seen
	@$(info later=[$@|$<|$(origin @)]):
first second stamp: ; @:
all: parent ; @:
