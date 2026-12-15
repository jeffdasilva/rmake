.PHONY: force
summary.txt index.txt &: force
	+@printf 'owner-new\n' > summary.txt; printf 'peer-new\n' > index.txt
	@echo later > forbidden
sample: force
	+@printf 'owner=[%s] peer=[%s]\n' '$(file <summary.txt)' '$(file <index.txt)'
