$(shell touch -d @1600000008 first; touch -d @1600000005 leaf; touch -d @1600000010 seed; touch -d @1600000020 second)
.SECONDARY:
.SECONDEXPANSION:
scope = GLOBAL
first: scope = FIRST
second: scope = SECOND
left: scope = LEFT
right: scope = RIGHT
first: left right ; @$(file >>events,consumer=$@ $(scope) $^ $?) :
second: left ; @$(file >>events,consumer=$@ $(scope) $^ $?) :
left right: leaf ; @$(file >>events,mid=$@ $(scope) $^ $?) :
leaf: seed
seed: $$(info seed $$@-$$(scope)) ; @$(file >>events,leaf=$@ $(scope) $^ $?) :
