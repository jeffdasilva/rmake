.SECONDEXPANSION:
topic.out: .SHELLSTATUS := 31
%.out: %.in $$(shell exit 7) ; @$(info recipe=[$(.SHELLSTATUS)|$(origin .SHELLSTATUS)]):
topic.in: ; @$(eval topic.out: override .SHELLSTATUS += $$(info edit=[$$(.SHELLSTATUS)])tail):
all: topic.out ; @:
