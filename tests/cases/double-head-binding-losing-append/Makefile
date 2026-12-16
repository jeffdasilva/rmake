parent:: first ; @$(shell exit 7):
parent:: second ; @$(shell exit 13):
first second: ; @:
all: parent
	@$(eval parent: .SHELLSTATUS += $$(info suffix=[$$@|$$<|$$(.SHELLSTATUS)])ignored):
	@$(eval parent: CHECK := $$(info retained=[$$(.SHELLSTATUS)|$$(origin .SHELLSTATUS)])):
