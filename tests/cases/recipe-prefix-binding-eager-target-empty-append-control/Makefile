all: .RECIPEPREFIX := !
all: CAP := $(eval .RECIPEPREFIX += $$(file >>reads,append-effect))
$(info prefix=$(origin .RECIPEPREFIX)|[$(.RECIPEPREFIX)])
all:
	@printf "tab\n"
