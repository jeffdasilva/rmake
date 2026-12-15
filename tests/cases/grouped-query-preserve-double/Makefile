.PHONY: force
summary.txt index.txt &:: force
	+@printf 'owner-new\n' > summary.txt
	@echo later > forbidden
both: summary.txt summary.txt index.txt sample
sample: force
	+@printf 'owner=[%s] peer=[%s]\n' '$(file <summary.txt)' '$(file <index.txt)'
