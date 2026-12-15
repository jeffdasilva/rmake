.SECONDEXPANSION:
%.out: %.mid ; @$(info top=[$@|$(.SHELLSTATUS)]):
%.mid: %.in $$(shell exit 7) ; @$(info middle=[$@|$<|$(.SHELLSTATUS)]):
item.in: ; @$(eval item.mid: CHECK := $$(shell exit 19)$$(info read=[$$@|$$*|$$<|$$(.SHELLSTATUS)]))$(info input=[$@|$(.SHELLSTATUS)]):
