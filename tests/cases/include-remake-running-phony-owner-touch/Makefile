ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent)
endif
$(info before rst=[$(MAKE_RESTARTS)] list=[$(MAKEFILE_LIST)])
-include gen.mk
$(info after rst=[$(MAKE_RESTARTS)] list=[$(MAKEFILE_LIST)] gen=[$(GEN)])
ifeq ($(GEN),)
.PHONY: inc.mk
define GRAPH
gen.mk: inc.mk opener .WAIT parent
	@printf 'GEN := ready\n' > $@
inc.mk:
	@printf 'owner start\n' > owner-started.txt; attempt=0; until test -f opened.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; touch -d @1600000002 inc.mk; printf 'owner completed\n' > owner-finished.txt; stat -c %Y inc.mk > owner-mtime.txt
opener:
	@$(if $(filter ready,$(shell attempt=0; until test -f owner-started.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf ready)),,$(error owner did not start))$(let LOCAL,v,$(eval -include inc.mk))printf 'opened [%s]\n' '$(MARK)' > opened.txt
parent: inc.mk
	@printf 'parent dep=[%s]\n' '$<' > parent-ran.txt
endef
$(eval $(value GRAPH))
endif
.PHONY: all
all:
	@printf 'goal rst=[%s] list=[%s] gen=[%s]\n' '$(MAKE_RESTARTS)' '$(MAKEFILE_LIST)' '$(GEN)' > goal.txt
