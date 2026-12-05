.DEFAULT_GOAL := all
literal\% .POSIX .ONESHELL .SECONDEXPANSION:
$(info flags=[$(.SHELLFLAGS)] default=[$(.DEFAULT_GOAL)])
P = expanded
all: $$(P)
	@held=one; printf 'first\n'
	@printf 'held=[%s]\n' "$${held-unset}"
$$(P): ; @printf 'literal prerequisite\n'
expanded: ; @printf 'expanded prerequisite\n'
