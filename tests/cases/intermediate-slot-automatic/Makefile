.SECONDEXPANSION:
topic.mid: @ := declared
READ = $(eval topic.mid: SNAP := $$(info named=[$$@|$$*|$$(origin @)]))
%.out: first %.mid ; @$(READ):
%.mid: %.in $$(shell exit 7) ; @$(info recipe=[$@|$*|$(origin @)]):
first: ; @$(READ):
topic.in: ; @$(READ):
all: topic.out ; @:
