STATE = $(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)
SET = $(eval owner: $$(shell :)SAVED := $$(STATE))
$(let .SHELLSTATUS,shadow,$(call SET))
$(info global=[$(STATE)])
owner: child
child owner other: ; @$(info $@=[$(STATE)] value=[$(SAVED)]):
