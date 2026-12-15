.SECONDEXPANSION:
item.mid: X := named
%.mid: X := pattern
%.out: before %.mid ; @:
%.mid: %.in $$(shell exit 5) ; @$(info recipe=[$@|$<|$(.SHELLSTATUS)|$(X)]):
before: ; @$(eval item.mid: SEEN := $$(shell exit 19)$$(info read=[$$@|$$*|$$(.SHELLSTATUS)|$$(X)])):
item.in: ; @$(info input=[$@|$(.SHELLSTATUS)|$(X)]):
