.SECONDEXPANSION:
EDIT = $(eval topic.out: @ += $$(info search=[$$@|$$<|$$*|$$(origin @)])tail)
%.out: %.in $$(EDIT) ; @$(info recipe=[$@|$<|$*|$(origin @)]):
topic.in: ; @:
all: topic.out ; @:
