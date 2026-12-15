.SECONDEXPANSION:
READ = $(eval item.out: SEEN := $$(info prior=[$$@|$$*|$$<|$$^|$$|]))
SEARCH = $(info later=[$@|$*|$<|$^|$|])$(READ)
item.out peer.out &:: first | early ; @:
item.out:: second | late
%.out: $$(SEARCH) %.in ; @$(info selected=[$@|$*|$<|$^|$|]):
item.in first second early late: ; @:
