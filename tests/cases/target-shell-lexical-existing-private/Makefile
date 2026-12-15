STATE = $(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)
owner: private .SHELLSTATUS := before
SET = $(eval owner: SAVED := $$(shell :)$$(STATE))
$(let .SHELLSTATUS,outer,$(SET)$(info reader=[$(STATE)]))
$(info global=[$(STATE)])
owner: child
child owner other: ; @$(info $@=[$(STATE)] value=[$(SAVED)]):
