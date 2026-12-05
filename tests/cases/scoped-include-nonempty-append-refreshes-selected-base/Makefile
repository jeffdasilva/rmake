X := global
parent: X := inherited
parent: child
	@printf 'parent=[%s]\n' '$(X)'
child:
	$(eval include edit.mk)@printf 'child=[%s]\n' '$(X)'
after: ; @printf 'global=[%s]\n' '$(X)'
