.SECONDEXPANSION:
%.mid: X := pattern
%.out: before %.mid ; @:
%.mid: %.in $$(shell exit 5) ; @$(info recipe=[$@|$*|$<|$(CAPTURE)]):
before: ; @$(eval item.mid: CAPTURE := $$@-$$*-$$(.SHELLSTATUS)-$$(X)):
item.in: ; @$(info input=[$@|$(CAPTURE)]):
