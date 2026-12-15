.PHONY: force
summary.txt: force
	+@:
	@echo later > forbidden
driver: summary.txt summary.txt sample
sample: force
	+@printf 'owner=[%s] peer=[%s]\n' '$(file <summary.txt)' '$(file <index.txt)'
