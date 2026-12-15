.PRECIOUS: summary.txt
.PHONY: force
summary.% index.% &: force
	+@printf 'owner-new\n' > summary.txt
	@echo later > forbidden
driver: summary.txt summary.txt sample
sample: force
	+@printf 'owner=[%s] peer=[%s]\n' '$(file <summary.txt)' '$(file <index.txt)'
