.DELETE_ON_ERROR:
.PHONY: force
summary.txt index.txt &: force
	+@printf 'owner-new\n' > summary.txt
	@echo later > forbidden
driver: summary.txt summary.txt sample
sample: force
	+@printf 'owner=[%s] peer=[%s]\n' '$(file <summary.txt)' '$(file <index.txt)'
