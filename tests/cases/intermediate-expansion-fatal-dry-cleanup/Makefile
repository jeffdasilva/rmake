.INTERMEDIATE: prior broken
all: prior .WAIT broken
prior: ; @$(file >prior,prior-output):
broken:
	@printf shell-output >broken
	@$(file >broken,later-expansion)$(error stopped later in expansion):
