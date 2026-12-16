.SECONDARY:
topic.mid: topic.in extra ; @$(info middle):
topic.in: ; +@$(info first)i=0; while test ! -f peer && test $$i -lt 50; do sleep .01; i=$$((i+1)); done
extra: ; @$(info extra):
other: ; @$(info other)$(file >peer,ready):
all: topic.mid other ; @$(info all):
