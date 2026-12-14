include settings.mk
settings.mk peer &: force
	@./prior
	@-./missing
	@touch continued
.PHONY: force
force:
all:
	@printf 'included=%s\n' '$(VALUE)'
