choose = $(if $(2),ALTERNATE,RESULT)
set = $(eval done: $$(call choose,key) := saved)
done: 2 := local
done: ; @:
later: ; @$(call set,a,b)$(eval done: CHECK := $$(info fields=[$$(RESULT)|$$(ALTERNATE)])):
