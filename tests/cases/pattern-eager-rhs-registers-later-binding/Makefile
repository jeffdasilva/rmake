scope-%: COLOR := $(info outer-begin)$(eval scope-%: COLOR := $(info inner)inner)$(info outer-end)outer
all: scope-one
scope-one: ; @$(info selected=[$(COLOR)]/$(origin COLOR)):
