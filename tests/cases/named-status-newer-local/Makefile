VIEW = $(info $@=[$(.SHELLSTATUS)])
WRITE = $(eval parent: CHECK := $$(shell exit $(1)))
parent: child ; @$(VIEW)$(shell exit 23)$(eval unrelated: X = marker)$(VIEW):
child: ; @$(call WRITE,13)$(VIEW)$(call WRITE,19)$(VIEW):
after: ; @$(eval parent: SEEN := $$(info saved=[$$@|$$(.SHELLSTATUS)])):
