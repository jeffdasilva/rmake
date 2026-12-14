.PHONY: all setup result.item
all: setup .WAIT result.item
PHASE := ordinary
setup: override VALUE := caller-shadow
ACTION = $(info pattern read target=[$@] mark=[$(VALUE)]/$(origin VALUE))$(eval %.item: VALUE = $$(file >>pattern.txt,pattern RHS target=[$$@] current-origin=[$$(origin VALUE)])pattern)

setup: WITNESS := $(ACTION)ready
setup:
	@$(info setup before launch value=[$(VALUE)]/$(origin VALUE))printf 'setup child=[%s] witness=[%s]\n' "$$VALUE" "$$WITNESS" > setup.txt

result.item:
	@$(info goal value=[$(VALUE)]/$(origin VALUE) flavor=[$(flavor VALUE)])printf 'result=[%s]\n' '$(VALUE)' > result.txt
