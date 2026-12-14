.PHONY: all setup result.item
all: setup .WAIT result.item
PHASE := ordinary

ACTION = $(info pattern read target=[$@] mark=[$(VALUE)]/$(origin VALUE))$(let VALUE,lexical,$(eval %.item: VALUE = $$(file >>pattern.txt,pattern RHS target=[$$@] current-origin=[$$(origin VALUE)])pattern))
export WITNESS = $(if $(and $(filter setup,$@),$(filter function,$(PHASE))),$(ACTION))marker
setup:
	@$(eval PHASE := function)$(info shell witness=[$(shell printf '%s' "$$WITNESS")])$(eval PHASE := ordinary)$(info setup before launch value=[$(VALUE)]/$(origin VALUE))printf 'setup child=[%s] witness=[%s]\n' "$$VALUE" "$$WITNESS" > setup.txt

result.item:
	@$(info goal value=[$(VALUE)]/$(origin VALUE) flavor=[$(flavor VALUE)])printf 'result=[%s]\n' '$(VALUE)' > result.txt
