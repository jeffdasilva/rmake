export X := global
.PHONY: all neighbor
a%: export X := scoped
all: ; $(eval include edit.mk)@printf 'target=[%s]/[%s]/[%s]\n' '$(X)' '$(shell printf '%s' "$${X-unset}")' "$${X-unset}"
neighbor: ; @printf 'neighbor=[%s]/[%s]\n' '$(X)' "$${X-unset}"
