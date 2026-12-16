.SECONDEXPANSION:
EDIT = $(eval topic.mid: * = named)
READ = $(eval topic.mid: SNAP := $$(info named=[$$@|$$*|$$(origin *)|$$(flavor *)]))
%.out: %.mid ; @:
%.mid %.peer &: %.in $$(EDIT) ; @$(READ):
topic.in: ; @$(READ):
all: topic.out ; @:
