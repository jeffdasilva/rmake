$(shell touch -d @1600000008 first; touch -d @1600000005 leaf; touch -d @1600000010 seed)
.DEFAULT_GOAL := first
.SECONDARY: left leaf seed
.SECONDEXPANSION:
scope = GLOBAL
first: private scope = FIRST
left: scope = LEFT
first: left | leaf ; @printf "first=%s\n" "$(scope)"
left: leaf ; @printf "left=%s\n" "$(scope)"
leaf: seed
seed: $$(info seed=$$(scope)) ; @:
%.unrelated: %.not-existing ; @:
