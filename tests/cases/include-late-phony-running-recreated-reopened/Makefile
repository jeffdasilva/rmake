$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent)
.PHONY: inc.mk
all: inc.mk opener restore reopen .WAIT parent
inc.mk:
	@printf 'owner started\n' > owner-started.txt; attempt=0; until test -f release.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf 'owner completed\n' > owner-finished.txt
opener:
	@$(if $(filter ready,$(shell attempt=0; until test -f owner-started.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf ready)),,$(error owner did not start))$(let LOCAL,lexical,$(eval -include inc.mk))printf 'opened [%s]\n' '$(MARK)' > opened.txt
	@$(shell rm inc.mk):
parent: inc.mk
	@printf 'dependency=%s\n' '$<' > parent-ran.txt
restore: opener
	@printf 'MARK := restored\n' > inc.mk; touch -d @1600000000 inc.mk; printf 'restored\n' > restored.txt
reopen: restore
	@$(eval include inc.mk)printf 'reopened [%s]\n' '$(MARK)' > release.txt
