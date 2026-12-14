.PHONY: all setup result.item
all: other .WAIT setup .WAIT result.item
PHASE := ordinary
setup: override VALUE := caller-shadow
other: override VALUE := destination-shadow
ACTION = $(info pattern read target=[$@] mark=[$(VALUE)]/$(origin VALUE))$(eval include rule.mk)

setup:
	@$(eval other: OBSERVED := $$(ACTION)ready)$(info setup before launch value=[$(VALUE)]/$(origin VALUE))printf 'setup child=[%s] witness=[%s]\n' "$$VALUE" "$$WITNESS" > setup.txt

result.item:
	@$(info goal value=[$(VALUE)]/$(origin VALUE) flavor=[$(flavor VALUE)])printf 'result=[%s]\n' '$(VALUE)' > result.txt

other:
	@$(info visited target=[$@] value=[$(VALUE)]/$(origin VALUE))printf 'visited\n' > prior.txt
