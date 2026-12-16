parent: .SHELLSTATUS := 31
parent peer &:: first ; @$(shell exit 7):
parent:: second ; @$(eval parent: override .SHELLSTATUS += $$(info suffix=[$$@|$$<|$$(.SHELLSTATUS)])tail)$(info later=[$(.SHELLSTATUS)]):
first second: ; @:
all: parent ; @$(eval parent: CHECK := $$(info head=[$$(.SHELLSTATUS)|$$(flavor .SHELLSTATUS)|$$(origin .SHELLSTATUS)])):
