.SECONDEXPANSION:
%.mid: .SHELLSTATUS := 31
%.out: %.mid ; @:
%.mid: %.in $$(shell exit 7) ; @$(info recipe=[$(.SHELLSTATUS)|$(origin .SHELLSTATUS)]):
topic.in: ; @$(info child=[$(.SHELLSTATUS)|$(origin .SHELLSTATUS)]):
all: topic.out ; @:
