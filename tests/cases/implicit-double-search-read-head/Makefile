.SECONDEXPANSION:
READ = $(eval item.out: SEEN := $$(info read=[$$@|$$*|$$<|$$^|$$+|$$||$$(.SHELLSTATUS)]))
item.out:: fixed fixed | stamp
item.out peer.out &:: tail ; @$(READ):
%.out: $$(shell exit 7) %.in ; @$(info recipe=[$@|$*|$<|$^|$+|$|]):
item.in: ; @$(READ):
fixed stamp tail: ; @:
