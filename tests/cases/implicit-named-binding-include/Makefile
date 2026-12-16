.SECONDEXPANSION:
%.out %.peer &: %.in $$(shell exit 7) ; @$(info recipe=[$(.SHELLSTATUS)]):
topic.in: ; @$(let TEMP,outer,$(eval include edit.mk))$(info child=[$(.SHELLSTATUS)]):
all: topic.out ; @:
