.SECONDEXPANSION:
topic.mid: .SHELLSTATUS := 31
%.out: %.mid ; @:
%.mid: %.in $$(shell exit 7) ; @$(shell exit 9)$(info recipe=[$(.SHELLSTATUS)|$(origin .SHELLSTATUS)]):
topic.in: ; @$(info child=[$(.SHELLSTATUS)|$(origin .SHELLSTATUS)]):
all: topic.out ; @$(eval topic.mid: SNAP := $$(info later=[$$(.SHELLSTATUS)|$$(origin .SHELLSTATUS)])):
