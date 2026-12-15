.SECONDEXPANSION:
item.out:: original
it%.out: $$(shell exit 13) missing ; @:
%.out: %.in ; @$(info selected=[$@|$*|$<|$^|$(.SHELLSTATUS)]):
item.in: ; @$(eval item.out: SEEN := $$(info read=[$$@|$$*|$$<|$$^|$$(.SHELLSTATUS)])):
original: ; @:
