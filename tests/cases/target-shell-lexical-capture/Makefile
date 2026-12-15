STATE = $(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)
SET = $(eval owner: SAVED != printf captured)
$(foreach .SHELLSTATUS,pass,$(SET)$(info reader=[$(STATE)]))
$(info global=[$(STATE)])
owner: child
child owner other: ; @$(info $@=[$(STATE)] value=[$(SAVED)]):
