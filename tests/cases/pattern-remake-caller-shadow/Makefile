PHASE := ordinary
stage.mk: override VALUE := caller-shadow
ACTION = $(info pattern read target=[$@] mark=[$(VALUE)]/$(origin VALUE))$(eval %.item: VALUE = $$(file >>pattern.txt,pattern RHS target=[$$@] current-origin=[$$(origin VALUE)])pattern)

include stage.mk result.item
$(info reader restart=[$(MAKE_RESTARTS)] selected=[$(SELECTED)] files=[$(MAKEFILE_LIST)])
.PHONY: all
all:
	@printf 'goal=[%s]\n' '$(SELECTED)' > goal.txt

stage.mk:
	@$(ACTION)$(info stage recipe target=[$@] value=[$(VALUE)]/$(origin VALUE))printf 'STAGE := ready\n' > stage.mk

result.item:
	@$(info result remake target=[$@] value=[$(VALUE)]/$(origin VALUE))printf 'SELECTED := %s\n' '$(VALUE)' > result.item
