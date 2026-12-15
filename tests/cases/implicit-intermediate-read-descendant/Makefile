.SECONDEXPANSION:
item.out peer.out &:: first ; @:
item.out:: fixed
%.out: %.mid ; @:
%.mid: %.in $$(shell exit 5) ; @$(info recipe=[$@|$*|$<|$^]):
item.in: ; @$(eval item.mid: SEEN := $$(info read=[$$@|$$*|$$<|$$^|$$(.SHELLSTATUS)])):
first fixed: ; @:
