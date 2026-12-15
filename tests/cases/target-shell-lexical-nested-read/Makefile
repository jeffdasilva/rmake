STATE = $(.SHELLSTATUS)|$(origin .SHELLSTATUS)|$(flavor .SHELLSTATUS)
INNER = $(eval owner: SAVED := $$(shell :)$$(STATE))
OUTER = $(eval other: SAVED := $$(INNER)$$(STATE))
$(let .SHELLSTATUS,outer,$(foreach .SHELLSTATUS,inner,$(OUTER)$(info loop=[$(STATE)]))$(info reader=[$(STATE)]))
$(info global=[$(STATE)])
owner: child
child owner other: ; @$(info $@=[$(STATE)] value=[$(SAVED)]):
