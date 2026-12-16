.SECONDEXPANSION:
topic.mid: .SHELLSTATUS := 31
%.out: %.mid ; @:
%.mid: %.in $$(shell exit 7) ; @$(info recipe=[$(.SHELLSTATUS)]):
topic.in: ; @$(let MODE,local,$(eval include edit.mk)):
all: topic.out ; @:
