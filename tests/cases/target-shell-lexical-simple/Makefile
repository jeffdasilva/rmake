STATE = $(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)
.SHELLSTATUS := initial
SET = $(eval owner: SAVED := $$(shell printf result)-$$(.SHELLSTATUS))
$(let .SHELLSTATUS,loop,$(SET)$(info reader=[$(STATE)]))
$(info global=[$(STATE)])
owner: child
child owner other: ; @$(info $@=[$(STATE)] value=[$(SAVED)]):
