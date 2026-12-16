parent:: first ; @$(shell exit 7):
parent:: editor .WAIT next ; @$(info later=[$@|$<|$(.SHELLSTATUS)]):
first: ; @:
editor: ; @$(eval parent: override .SHELLSTATUS := 22):
next: ; @$(info next=[$(.SHELLSTATUS)]):
all: parent ; @$(eval parent: CHECK := $$(info head=[$$@|$$<|$$(.SHELLSTATUS)])):
