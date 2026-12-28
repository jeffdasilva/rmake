$(shell touch -d @1600000020 first; touch -d @1600000005 leaf; touch -d @1600000030 seed; touch -d @1600000020 second)
.SECONDARY: left right leaf seed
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
