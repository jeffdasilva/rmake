STATE = $(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)
SET = $(eval owner: SAVED := $$(let .SHELLSTATUS,active,$$(shell :)$$(STATE)))
$(let .SHELLSTATUS,outer,$(SET)$(info reader=[$(STATE)]))
$(info global=[$(STATE)])
owner: child
child owner other: ; @$(info $@=[$(STATE)] value=[$(SAVED)]):
