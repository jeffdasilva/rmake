.SECONDEXPANSION:
X := global
%.mid: X := pattern
item.mid: extra
%.out: before %.mid ; @:
%.mid: %.in $$(shell exit 5) ; @$(info recipe=[$@|$<|$(.SHELLSTATUS)|$(X)]):
before: ; @$(eval item.mid: SEEN := $$(info read=[$$@|$$*|$$(.SHELLSTATUS)|$$(X)])):
item.in extra: ; @:
