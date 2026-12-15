VIEW = $(info $@=[$(.SHELLSTATUS)|$(origin .SHELLSTATUS)])
parent: child sibling ; @$(VIEW):
child: ; @$(VIEW)$(eval parent: CHECK := $$(shell exit 19))$(VIEW):
sibling: ; @$(VIEW):
