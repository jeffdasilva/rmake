parent:: first ; @:
parent:: second ; @:
first second: ; @:
all: parent
	@$(eval parent: ^ ?= $$(error unexpected conditional RHS)):
	@$(eval parent: CHECK := $$(info head=[$$^|$$(origin ^)])):
