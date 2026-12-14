include lib.a(item.o)
lib.a(item.o): force
	@./prior
	@-./missing
	@touch continued
.PHONY: force
force:
all:
	@printf 'included=%s\n' '$(VALUE)'
