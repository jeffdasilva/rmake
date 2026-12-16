.SECONDEXPANSION:
topic.mid: private .SHELLSTATUS := 31
%.out: %.mid $$(shell exit 13) ; @:
%.mid %.peer: %.in $$(shell exit 7) ; @$(info recipe=[$(.SHELLSTATUS)]):
topic.in: ; @$(info child=[$(.SHELLSTATUS)]):
all: topic.out ; @:
