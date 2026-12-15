.SECONDEXPANSION:
%.out: %.mid ; @:
it%.mid: $$(shell exit 7) missing ; @:
%.mid: %.in ; @$(info recipe=[$@|$*|$<|$(.SHELLSTATUS)]):
item.in: ; @$(eval item.mid: SEEN := $$(info read=[$$@|$$*|$$<|$$(.SHELLSTATUS)])):
