.SECONDEXPANSION:
READ = $(eval item.mid: SEEN := $$(info read=[$$@|$$*|$$<|$$(.SHELLSTATUS)]))
%.out: %.mid ; @:
%.mid: %.step $$(shell exit 5) ; @:
%.step: %.in $$(shell exit 11) ; @:
item.in: $$(READ) ; @$(info input=[$@|$(.SHELLSTATUS)]):
